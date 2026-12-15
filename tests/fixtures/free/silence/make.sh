#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# One second of silence in each format ffmpeg can write, for the tag-writing tests
# (Phase 6, criterion 1). Generated, so nobody's music is committed. Run from this folder.
set -euo pipefail
silence=(-f lavfi -i "anullsrc=r=44100:cl=mono" -t 1 -map_metadata -1 -y -loglevel error)
ffmpeg "${silence[@]}" -c:a libmp3lame -b:a 32k silence.mp3
ffmpeg "${silence[@]}" -c:a flac silence.flac
ffmpeg "${silence[@]}" -c:a libvorbis -q:a 0 silence.ogg
ffmpeg "${silence[@]}" -ar 48000 -c:a libopus -b:a 16k silence.opus
ffmpeg "${silence[@]}" -c:a aac -b:a 32k silence.m4a
ffmpeg "${silence[@]}" -c:a alac silence-alac.m4a
ffmpeg "${silence[@]}" -t 0.2 -c:a pcm_s16le silence.wav
ffmpeg "${silence[@]}" -t 0.2 -c:a pcm_s16be silence.aiff
ffmpeg "${silence[@]}" -c:a wmav2 -b:a 32k silence.wma
ffmpeg "${silence[@]}" -c:a wavpack silence.wv
