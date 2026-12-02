"""Preview an explicit album tag plan or write verified copies."""

import argparse
from datetime import date
from io import BytesIO
import json
from pathlib import Path, PureWindowsPath
import re
import shutil
import sys
import tempfile
from typing import NamedTuple

from mutagen import MutagenError, id3
from mutagen.flac import FLAC, Picture
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm
from PIL import Image


READERS = {".mp3": MP3, ".flac": FLAC, ".m4a": MP4}
FIELDS = {
    "title": ("TIT2", "TITLE", "©nam"),
    "artist": ("TPE1", "ARTIST", "©ART"),
    "album": ("TALB", "ALBUM", "©alb"),
    "album_artist": ("TPE2", "ALBUMARTIST", "aART"),
    "date": ("TDRC", "DATE", "©day"),
    "genre": ("TCON", "GENRE", "©gen"),
    "composer": ("TCOM", "COMPOSER", "©wrt"),
    "comment": ("COMM::eng", "COMMENT", "©cmt"),
    "producer": ("TXXX:PRODUCER", "PRODUCER", "----:com.apple.iTunes:PRODUCER"),
    "label": ("TPUB", "LABEL", "----:com.apple.iTunes:LABEL"),
    "catalog_number": (
        "TXXX:CATALOGNUMBER", "CATALOGNUMBER", "----:com.apple.iTunes:CATALOGNUMBER"
    ),
    "barcode": ("TXXX:BARCODE", "BARCODE", "----:com.apple.iTunes:BARCODE"),
    "isrc": ("TSRC", "ISRC", "----:com.apple.iTunes:ISRC"),
}
NUMBERS = {
    "track": ("TRCK", "TRACKNUMBER", "TRACKTOTAL", "TOTALTRACKS", "trkn"),
    "disc": ("TPOS", "DISCNUMBER", "DISCTOTAL", "TOTALDISCS", "disk"),
}


class Cover(NamedTuple):
    data: bytes
    mime: str
    width: int
    height: int


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def validate_tags(tags, label):
    if not isinstance(tags, dict):
        raise ValueError(f"{label} must be a JSON object")
    for key, value in tags.items():
        if key not in FIELDS and key not in NUMBERS:
            raise ValueError(f"{label}: unsupported field {key!r}")
        if not isinstance(value, str) or not value.strip() or "\0" in value:
            raise ValueError(f"{label}.{key}: expected a nonempty string without NUL")
        if key in NUMBERS and not re.fullmatch(r"[1-9][0-9]{0,4}(/[1-9][0-9]{0,4})?", value):
            raise ValueError(f"{label}.{key}: use a number or 'number/total'")
        if key == "date":
            if not re.fullmatch(r"[0-9]{4}(-[0-9]{2}-[0-9]{2})?", value):
                raise ValueError(f"{label}.date: use YYYY or YYYY-MM-DD")
            date.fromisoformat(value if len(value) > 4 else f"{value}-01-01")


def local_path(value, root):
    if not isinstance(value, str) or not value or "\\" in value:
        raise ValueError(f"Use an album-relative path with '/' separators: {value!r}")
    relative = Path(value)
    if relative.is_absolute() or PureWindowsPath(value).drive or ".." in relative.parts:
        raise ValueError(f"Path must stay inside the album: {value!r}")
    resolved = (root / relative).resolve(strict=True)
    resolved.relative_to(root)
    if not resolved.is_file():
        raise ValueError(f"Expected a file: {value!r}")
    return relative, resolved


def read_cover(path):
    data = path.read_bytes()
    with Image.open(BytesIO(data)) as image:
        mime = {"JPEG": "image/jpeg", "PNG": "image/png"}.get(image.format)
        if mime is None:
            raise ValueError("The cover must be a JPEG or PNG")
        width, height = image.size
        image.verify()
    return Cover(data, mime, width, height)


def read_audio(path, extension):
    return READERS[extension](path)


def first(tags, key, default=""):
    values = tags.get(key)
    return values[0] if values else default


def read_tag(audio, field):
    tags = audio.tags or {}
    if field in NUMBERS:
        mp3, flac, total_key, total_alias, m4a = NUMBERS[field]
        if isinstance(audio, MP3):
            frame = tags.get(mp3)
            return str(frame.text[0]) if frame and frame.text else ""
        if isinstance(audio, FLAC):
            value = first(tags, flac)
            total = first(tags, total_key) or first(tags, total_alias)
            return f"{value}/{total}" if value and "/" not in value and total else value
        number, total = first(tags, m4a, (0, 0))
        return f"{number}/{total}" if number and total else str(number or "")

    mp3, flac, m4a = FIELDS[field]
    if isinstance(audio, MP3):
        frame = tags.get(mp3)
        values = [str(value) for value in frame.text] if frame else []
    elif isinstance(audio, FLAC):
        values = tags.get(flac, [])
    else:
        values = [
            value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value
            for value in tags.get(m4a, [])
        ]
    if len(values) > 1:
        return values
    return values[0] if values else ""


def target_number(value, before, field):
    number, slash, total = value.partition("/")
    if not slash:
        _, _, total = before.partition("/")
    if total:
        if not re.fullmatch(r"[0-9]{1,5}", total) or not int(number) <= int(total) <= 65535:
            raise ValueError(f"{field}: specify a valid total for {value!r} (existing {before!r})")
        number = f"{number}/{int(total)}"
    if int(value.split("/")[0]) > 65535:
        raise ValueError(f"{field}: number must be at most 65535")
    return number


def write_tag(audio, field, value):
    tags = audio.tags
    if field in NUMBERS:
        mp3, flac, total_key, total_alias, m4a = NUMBERS[field]
        number, _, total = value.partition("/")
        if isinstance(audio, MP3):
            tags.add(getattr(id3, mp3)(encoding=id3.Encoding.UTF8, text=[value]))
        elif isinstance(audio, FLAC):
            tags[flac] = [number]
            if total:
                tags[total_key] = [total]
                if total_alias in tags:
                    tags[total_alias] = [total]
        else:
            tags[m4a] = [(int(number), int(total or 0))]
        return

    mp3, flac, m4a = FIELDS[field]
    if isinstance(audio, MP3):
        frame, _, suffix = mp3.partition(":")
        options = {"encoding": id3.Encoding.UTF8, "text": [value]}
        if frame == "COMM":
            options.update(desc="", lang="eng")
        if frame == "TXXX":
            options["desc"] = suffix
        tags.add(getattr(id3, frame)(**options))
    elif isinstance(audio, FLAC):
        tags[flac] = [value]
    else:
        tags[m4a] = [MP4FreeForm(value.encode("utf-8")) if m4a.startswith("----:") else value]


def pictures(audio):
    if isinstance(audio, MP3):
        return (audio.tags or id3.ID3()).getall("APIC")
    if isinstance(audio, FLAC):
        return audio.pictures
    return (audio.tags or {}).get("covr", [])


def set_cover(audio, cover):
    if isinstance(audio, MP3):
        retained = set()
        for picture in pictures(audio):
            if picture.type == id3.PictureType.COVER_FRONT:
                del audio.tags[picture.HashKey]
            else:
                retained.add(picture.desc)
        description = "Front cover"
        while description in retained:
            description += " "
        audio.tags.add(id3.APIC(
            encoding=id3.Encoding.UTF8, mime=cover.mime, type=id3.PictureType.COVER_FRONT,
            desc=description, data=cover.data,
        ))
    elif isinstance(audio, FLAC):
        retained = [
            picture for picture in audio.pictures if picture.type != id3.PictureType.COVER_FRONT
        ]
        front = Picture()
        front.type = id3.PictureType.COVER_FRONT
        front.mime, front.width, front.height, front.data = (
            cover.mime, cover.width, cover.height, cover.data
        )
        audio.clear_pictures()
        audio.add_picture(front)
        for picture in retained:
            audio.add_picture(picture)
    else:
        image_format = MP4Cover.FORMAT_PNG if cover.mime == "image/png" else MP4Cover.FORMAT_JPEG
        audio.tags["covr"] = [MP4Cover(cover.data, imageformat=image_format), *pictures(audio)[1:]]


def front_covers(audio):
    if isinstance(audio, MP4):
        return [bytes(image) for image in pictures(audio)[:1]]
    return [
        image.data for image in pictures(audio) if image.type == id3.PictureType.COVER_FRONT
    ]


def make_plan(manifest, root):
    with manifest.open(encoding="utf-8-sig") as handle:
        data = json.load(handle, object_pairs_hook=unique_object)
    if not isinstance(data, dict) or data.keys() - {"album_tags", "cover", "tracks"}:
        raise ValueError("The plan must be an object with album_tags, cover and tracks")
    shared = data.get("album_tags", {})
    validate_tags(shared, "album_tags")
    if shared.keys() & {"title", "track"}:
        raise ValueError("Set title and track per file")
    cover = None
    if "cover" in data:
        _, path = local_path(data["cover"], root)
        cover = read_cover(path)
    rows = data.get("tracks")
    if not isinstance(rows, list) or not rows:
        raise ValueError("The plan must include a nonempty tracks list")
    plan = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"file", "tags"}:
            raise ValueError("Each track must have file and tags")
        relative, source = local_path(row["file"], root)
        extension = relative.suffix.lower()
        if source in seen or extension not in READERS:
            raise ValueError(f"Duplicate or unsupported audio file: {relative}")
        seen.add(source)
        validate_tags(row["tags"], row["file"])
        audio = read_audio(source, extension)
        requested = {**shared, **row["tags"]}
        proposed = {}
        changes = {}
        for field, value in requested.items():
            before = read_tag(audio, field)
            proposed[field] = target_number(value, before, field) if field in NUMBERS else value
            changes[field] = {"before": before, "after": proposed[field]}
        plan.append((relative, source, proposed, {
            "file": relative.as_posix(), "tags": changes,
            "cover": {
                "embedded_before": len(pictures(audio)),
                "action": "set_front" if cover else "keep",
            },
        }))
    return plan, cover


def write_copy(source, destination, extension, expected, cover):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    if not expected and cover is None:
        return
    audio = read_audio(destination, extension)
    if audio.tags is None:
        audio.add_tags()
    for field, value in expected.items():
        write_tag(audio, field, value)
    if cover:
        set_cover(audio, cover)
    if isinstance(audio, MP3) and audio.tags.version[:2] == (2, 3):
        audio.tags.update_to_v23()
        audio.save(v2_version=3)
    else:
        audio.save()

    verified = read_audio(destination, extension)
    for field, value in expected.items():
        if read_tag(verified, field) != value:
            raise ValueError(f"{source.name}: round-trip mismatch for {field}")
    if cover and front_covers(verified) != [cover.data]:
        raise ValueError(f"{source.name}: front cover did not survive write-back")


def apply_plan(plan, cover, output):
    if output.exists() or output.is_symlink():
        raise ValueError(f"Output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".album-tags-", dir=output.parent) as folder:
        staged = Path(folder) / "verified"
        for relative, source, tags, _ in plan:
            try:
                write_copy(source, staged / relative, relative.suffix.lower(), tags, cover)
            except (ValueError, OSError, MutagenError) as error:
                raise ValueError(f"{relative.as_posix()}: {error}") from error
        if output.exists() or output.is_symlink():
            raise ValueError(f"Output already exists: {output}")
        staged.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("album", type=Path, help="Root of the local album")
    parser.add_argument("manifest", type=Path, help="Path to the UTF-8 JSON plan")
    parser.add_argument("--output", type=Path, help="Write verified copies to a new directory")
    args = parser.parse_args()
    try:
        plan, cover = make_plan(args.manifest, args.album.resolve(strict=True))
        if args.output:
            output = args.output.absolute()
            apply_plan(plan, cover, output)
            result = {"mode": "applied", "output": str(output), "verified": len(plan)}
        else:
            result = {"mode": "preview", "tracks": [entry[3] for entry in plan]}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, MutagenError, Image.DecompressionBombError) as error:
        parser.exit(1, f"error: {error}\n")


if __name__ == "__main__":
    main()
