# SPDX-License-Identifier: GPL-3.0-or-later
# One image (the wiki's Architecture page, section 5). Base images are pinned by
# digest and upgraded on purpose. Checked on 15 December 2026:
# python:3.14-slim (Debian 13) and node:24-slim, both last updated in December 2026.
# They are pulled from Google's mirror of Docker Hub (mirror.gcr.io), which serves the
# same digests: Docker Hub refused GitHub's runners on 16 December 2026 (HTTP 429).

# 1. The screens, built with Node; Node does not reach the final image.
FROM mirror.gcr.io/library/node:24-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8 AS screens
WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY ui/ ./
RUN npm run check && npm run build

# 2. curator-hear, which decodes every file whole for the health check (native/hear.c, decision
# 0125), built against the FFmpeg libraries of the Debian the service runs on; the compiler does
# not reach the final image.
FROM mirror.gcr.io/library/python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e AS hear
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libc6-dev pkg-config \
        libavcodec-dev libavformat-dev libavutil-dev
COPY native/hear.c ./
RUN gcc -O2 -Wall -Wextra -Werror -o /curator-hear hear.c \
        $(pkg-config --cflags --libs libavformat libavcodec libavutil) -lm

# 3. The service.
FROM mirror.gcr.io/library/python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    CURATOR_PORT=8484 \
    CURATOR_CONFIG=/config \
    CURATOR_UI=/app/ui \
    CURATOR_ACOUSTID_APP_KEY_FILE=/app/acoustid-app-key
WORKDIR /app
# Chromaprint's fpcalc, for AcoustID fingerprints (the wiki's Architecture page, section 5);
# GnuPG's gpgv, which checks the plugin catalogue's signature (decision 0030), the base
# image's apt verifying with Sequoia's sqv instead; opusdec, which decodes Opus for the
# sound analysis, since Essentia's own loaders crash on it (decision 0047); and flac, which
# compares a file with its own checksum, for the health check (decision 0113). fpcalc brings the
# FFmpeg libraries that curator-hear uses too.
RUN apt-get update \
    && apt-get install -y --no-install-recommends flac libchromaprint-tools gpgv opus-tools \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml requirements.lock README.md LICENSE ./
COPY src ./src
COPY tools/licences.py tools/debian_licences.py ./tools/
# The packages in exactly the versions of requirements.lock, checked against their checksums, so
# that a release is what its candidate was (tools/lock.py makes the list).
# The licence lists of everything installed: the Python packages, checked against GPL-3.0
# (Phase 3, criterion 7), and the Debian packages with their sources (ph-first-release, M16).
RUN pip install --no-compile --require-hashes --no-deps -r requirements.lock \
    && pip install --no-compile --no-deps . \
    && mkdir -p /app/licences \
    && python tools/licences.py /app/licences/python.json \
    && python tools/debian_licences.py /app/licences/debian.json
# Where the source of each part is (GPL-3.0 section 6(d), decision 0036).
COPY docker/SOURCES.txt /app/licences/SOURCES.txt
# The curator's AcoustID application key (decision 0015), from the build secret
# acoustid_app_key: it ships in the image, but stays out of Git and of the
# build history. Readable by whichever PUID the service runs as.
RUN --mount=type=secret,id=acoustid_app_key,required=false \
    if [ -s /run/secrets/acoustid_app_key ]; then \
        install -m 0644 /run/secrets/acoustid_app_key /app/acoustid-app-key; \
    fi
COPY --from=hear /curator-hear /usr/local/bin/curator-hear
COPY --from=screens /ui/dist /app/ui
RUN mv /app/ui/licences.json /app/licences/screens.json \
    && mv /app/ui/licences /app/licences/screens
COPY docker/entrypoint.sh /usr/local/bin/curator-entrypoint
EXPOSE 8484
VOLUME ["/config"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ['CURATOR_PORT'], timeout=4)"]
# The release or the commit it was built from, for the diagnostics.
ARG CURATOR_BUILD=
ENV CURATOR_BUILD=$CURATOR_BUILD
ENTRYPOINT ["curator-entrypoint"]
CMD ["python", "-m", "gexis_curator"]
