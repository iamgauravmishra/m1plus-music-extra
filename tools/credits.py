#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["mutagen==1.47.0"]
# ///
"""Build the M1+ Music contributor index on a mounted SD card."""

import argparse
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unicodedata


ROLES = {
    'lyricist': 0, 'lyricists': 0, 'producer': 1, 'producers': 1,
    'performer': 2, 'performers': 2, 'instrumentalist': 2, 'musician': 2,
    'engineer': 3, 'recordingengineer': 3, 'mixingengineer': 3, 'mixengineer': 3, 'masteringengineer': 3,
    'arranger': 4, 'conductor': 5,
}
ID3_KEYS = {'TEXT': 0, 'TPE3': 5, 'TPRO': 1}
AUDIO_EXTENSIONS = {
    '.flac', '.wav', '.mp3', '.mp2', '.aiff', '.aif', '.aifc', '.m4a', '.mp4', '.alac',
    '.ogg', '.opus', '.oga', '.dsf', '.dff', '.ape', '.wv', '.wma', '.tta',
}
LINK_COUNT = 8
NAME_MAX = 96
PATH_MAX = 384
PERSON_MAX = 4096
FILE_MAX = 256 * 1024
FNV_SEED = 2166136261
FNV_PRIME = 16777619


def fnv(data, seed=FNV_SEED):
    for byte in data:
        seed = ((seed ^ byte) * FNV_PRIME) & 0xffffffff
    return f'{seed:08x}'


def valid_text(value, limit):
    try:
        data = value.encode('utf-8')
    except UnicodeError:
        return False
    return bool(data) and len(data) <= limit and not any(byte < 32 or byte == 127 for byte in data)


def role_key(value):
    return re.sub(r'[^a-z]', '', value.casefold())


def person_lines(value, *, instrument_suffix=False):
    if isinstance(value, bytes):
        value = value.decode('utf-8', errors='strict')
    if not isinstance(value, str):
        return
    for part in value.split(';'):
        name = unicodedata.normalize('NFC', part.strip())
        if instrument_suffix:
            name = re.sub(r' \([^()]+\)$', '', name).strip()
        if valid_text(name, NAME_MAX):
            yield name


def contributors(tags):
    """Return supported role/name pairs from Vorbis, ID3 and MP4 tags."""
    for key, value in tags.items():
        tail = key.rsplit(':', 1)[-1]
        role = ID3_KEYS.get(key, ROLES.get(role_key(tail)))
        performer_tag = role_key(tail) in {'performer', 'performers'}
        if key in {'TMCL', 'TIPL', 'IPLS'}:
            for tagged_role, person in value.people:
                mapped = 2 if key == 'TMCL' else ROLES.get(role_key(tagged_role))
                if mapped is not None:
                    for name in person_lines(person):
                        yield mapped, name
        elif role is not None:
            values = getattr(value, 'text', value)
            if isinstance(values, (str, bytes)):
                values = (values,)
            if isinstance(values, (list, tuple)):
                for item in values:
                    try:
                        for name in person_lines(item, instrument_suffix=performer_tag):
                            yield role, name
                    except UnicodeError:
                        continue


def collect(card, read_tags):
    tracks = {}
    names = {}
    people = {}
    skipped = 0
    for folder, dirs, files in os.walk(card, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and not (Path(folder) / d).is_symlink())
        for filename in sorted(files):
            path = Path(folder) / filename
            if path.is_symlink() or path.suffix.lower() not in AUDIO_EXTENSIONS:
                continue
            rel = path.relative_to(card).as_posix()
            if not valid_text(rel, PATH_MAX):
                skipped += 1
                continue
            try:
                roles = sorted(set(contributors(read_tags(path) or {})))
            except (OSError, ValueError) as exc:
                print(f'Skipped {rel}: {exc}', file=sys.stderr)
                skipped += 1
                continue
            if not roles:
                continue
            keys = []
            for role, name in roles:
                key = role, name.casefold()
                if key not in keys:
                    keys.append(key)
                    names.setdefault(key, name)
                    people.setdefault(key, set()).add(rel)
            tracks[rel] = keys[:LINK_COUNT]
    return tracks, names, people, skipped


def make_records(stage, tracks, names, people):
    """Write only into a fresh directory. Exclusive creation detects hash collisions."""
    by_track = stage / 'tracks'
    by_person = stage / 'people'
    by_track.mkdir()
    by_person.mkdir()
    for rel, keys in tracks.items():
        key = fnv(rel.encode())
        fields = ''.join(f'{role}\t{names[role, folded]}\n' for role, folded in keys)
        with (by_track / key).open('xb') as stream:
            stream.write(f'M1C1\n{rel}\n{fields}'.encode())
    for (role, folded), paths in people.items():
        name = names[role, folded]
        key = fnv(name.encode(), ((FNV_SEED ^ role) * FNV_PRIME) & 0xffffffff)
        data = f'M1P1\n{role}\t{name}\n' + ''.join(rel + '\n' for rel in sorted(paths))
        encoded = data.encode()
        if len(paths) > PERSON_MAX or len(encoded) > FILE_MAX:
            raise ValueError(f'{name!r} exceeds the player’s contributor index limit')
        with (by_person / key).open('xb') as stream:
            stream.write(encoded)


def build(card, read_tags):
    tracks, names, people, skipped = collect(card, read_tags)
    parent = card / '.m1plus'
    output = parent / 'credits'
    if parent.is_symlink() or output.is_symlink() or (output.exists() and not output.is_dir()):
        raise ValueError('The card’s credits folder must be a regular directory')
    parent.mkdir(exist_ok=True)
    # Stage both directions before publishing. Roll back the directory swap if publication fails.
    temp = Path(tempfile.mkdtemp(prefix='.credits-', dir=parent))
    stage = temp / 'new'
    previous = temp / 'previous'
    published = False
    try:
        stage.mkdir()
        make_records(stage, tracks, names, people)
        if output.exists():
            output.rename(previous)
        try:
            stage.rename(output)
            published = True
        except OSError:
            if previous.exists():
                try:
                    previous.rename(output)
                except OSError as exc:
                    raise OSError(f'Existing index saved at {previous}') from exc
            raise
    finally:
        if published or not previous.exists():
            shutil.rmtree(temp, ignore_errors=True)
    return len(tracks), len(people), skipped


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('card', type=Path, help='Root of the mounted SD card')
    args = ap.parse_args()
    card = args.card.resolve()
    if not card.is_dir():
        ap.error(f'Card root is not a directory: {card}')
    try:
        from mutagen import File, MutagenError
    except ImportError:
        ap.error('Install mutagen or use uv run --script tools/credits.py CARD')

    def read_tags(path):
        try:
            audio = File(path)
        except MutagenError as exc:
            raise ValueError(str(exc)) from exc
        return audio.tags if audio is not None else None

    try:
        songs, people, skipped = build(card, read_tags)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    print(f'Indexed {people} contributor roles in {songs} tracks ({skipped} files skipped).')


if __name__ == '__main__':
    main()
