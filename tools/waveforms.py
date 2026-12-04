#!/usr/bin/env python3
"""Prepare Now Playing waveform sidecars from music on a mounted SD card."""

import argparse
from array import array
from math import sqrt
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import NamedTemporaryFile
from time import monotonic


BINS = 96
RATE = 8000
CHANNELS = 2
WINDOW = RATE // 16
MAX_FRAMES = RATE * 12 * 3600
EXTENSIONS = {'.flac', '.wav', '.aif', '.aiff', '.alac', '.m4a', '.mp3', '.ogg', '.opus', '.ape', '.wv', '.aac'}


def envelope(track, report):
    """Decode on the PC into small stereo blocks, retaining a peak from either channel."""
    cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-i', str(track), '-map', '0:a:0',
           '-ar', str(RATE), '-ac', str(CHANNELS), '-f', 's16le', 'pipe:1']
    peaks = array('H')
    frames = 0
    frame_bytes = 2 * CHANNELS
    report(track, 0)
    next_report = monotonic() + 1
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        try:
            while block := proc.stdout.read(WINDOW * frame_bytes):
                if len(block) % frame_bytes:
                    raise ValueError('incomplete audio frame')
                frames += len(block) // frame_bytes
                if frames > MAX_FRAMES:
                    raise ValueError('track exceeds 12 hours')
                samples = array('h', block)
                if sys.byteorder != 'little':
                    samples.byteswap()
                peaks.append(max(max(samples), -min(samples)))
                now = monotonic()
                if now >= next_report:
                    report(track, frames // RATE)
                    next_report = now + 1
        except BaseException:
            proc.kill()
            raise
        if proc.wait() or not frames:
            raise ValueError('FFmpeg could not decode the track')
    buckets = []
    for i in range(BINS):
        start = i * len(peaks) // BINS
        end = max(start + 1, (i + 1) * len(peaks) // BINS)
        buckets.append(max(peaks[start:end]))
    top = max(buckets)
    data = bytes(round(255 * sqrt(peak / top)) if top else 0 for peak in buckets)
    return struct.pack('<4sI', b'M1W1', max(1, round(frames * 1000 / RATE))) + data


def write_track(track, force, report):
    target = track.parent / '.m1wave' / track.name
    if not force and target.is_file() and target.stat().st_mtime_ns >= track.stat().st_mtime_ns:
        with target.open('rb') as sidecar:
            old = sidecar.read(9 + BINS)
        if len(old) == 8 + BINS and old.startswith(b'M1W1') and any(old[4:8]):
            return False
    data = envelope(track, report)
    target.parent.mkdir(exist_ok=True)
    temp_path = None
    try:
        with NamedTemporaryFile(dir=target.parent, delete=False) as temp:
            temp_path = Path(temp.name)
            temp.write(data)
        temp_path.replace(target)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return True


def tracks(root):
    if root.is_file():
        if root.suffix.lower() in EXTENSIONS:
            yield root
        return
    for directory, names, files in root.walk():
        names[:] = [name for name in names if not name.startswith('.') and name not in ('Podcasts', 'Audiobooks')]
        for name in files:
            item = directory / name
            if not name.startswith('.') and item.suffix.lower() in EXTENSIONS and not item.is_symlink():
                yield item


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path, help='A file, music folder, or SD card root')
    parser.add_argument('--force', action='store_true', help='Regenerate existing waveforms')
    args = parser.parse_args()
    if not shutil.which('ffmpeg'):
        parser.error('Install FFmpeg first')
    if not args.path.exists():
        parser.error('The file or folder does not exist')
    written = current = failed = 0
    interactive = sys.stderr.isatty()
    stopped = False
    next_scan_report = 0

    def show(message, overwrite=False):
        prefix, end = ('\r\x1b[K', '') if interactive and overwrite else ('', '\n')
        print(f'{prefix}{message}', end=end, file=sys.stderr, flush=True)

    def report(track, seconds):
        if seconds and not interactive:
            return
        mins, secs = divmod(seconds, 60)
        show(f'{written} saved · {current} current · Reading {track.name!r} ({mins}:{secs:02d} decoded)',
             overwrite=True)

    def clear_report():
        if interactive:
            print('\r\x1b[K', end='', file=sys.stderr, flush=True)

    show('Checking for music and existing waveform previews…')
    try:
        for track in tracks(args.path.resolve()):
            try:
                if write_track(track, args.force, report):
                    written += 1
                else:
                    current += 1
                    now = monotonic()
                    if interactive and now >= next_scan_report:
                        show(f'{written} saved · {current} current · Checking existing previews…', overwrite=True)
                        next_scan_report = now + 1
            except (OSError, ValueError) as error:
                failed += 1
                clear_report()
                print(f'{track}: {error}', file=sys.stderr)
    except KeyboardInterrupt:
        stopped = True
    clear_report()
    state = 'Stopped. ' if stopped else ''
    print(f'{state}{written} written, {current} current, {failed} failed', flush=True)
    return 130 if stopped else int(failed > 0)


if __name__ == '__main__':
    sys.exit(main())
