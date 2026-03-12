#!/usr/bin/env python3
from __future__ import annotations

import csv
import hashlib
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CORPUS_DIR = ROOT / "corpus"
GENERATED_DIR = CORPUS_DIR / "generated"
MANIFEST_PATH = CORPUS_DIR / "manifest.tsv"


@dataclass
class FrameInfo:
    frame_size: int
    tag_offset: int
    has_crc: bool
    mpeg_version: str
    channel_mode: str


BITRATE_TABLE = {
    ("mpeg1", "layer3"): [
        None,
        32,
        40,
        48,
        56,
        64,
        80,
        96,
        112,
        128,
        160,
        192,
        224,
        256,
        320,
        None,
    ],
    ("mpeg2", "layer3"): [
        None,
        8,
        16,
        24,
        32,
        40,
        48,
        56,
        64,
        80,
        96,
        112,
        128,
        144,
        160,
        None,
    ],
}

SAMPLE_RATE_TABLE = {
    "mpeg1": [44100, 48000, 32000, None],
    "mpeg2": [22050, 24000, 16000, None],
    "mpeg2.5": [11025, 12000, 8000, None],
}


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def generate_mp3(output: Path, extra_args: list[str]) -> None:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=1000:sample_rate=44100:duration=1",
        "-ac",
        "2",
        "-ar",
        "44100",
        "-c:a",
        "libmp3lame",
        "-id3v2_version",
        "0",
        "-write_id3v1",
        "0",
        "-map_metadata",
        "-1",
        *extra_args,
        str(output),
    ]
    run(cmd)


def parse_first_frame(data: bytes) -> FrameInfo:
    if len(data) < 4:
        raise ValueError("buffer too small for MPEG header")

    header = int.from_bytes(data[:4], "big")
    sync = (header >> 21) & 0x7FF
    version_id = (header >> 19) & 0x3
    layer_id = (header >> 17) & 0x3
    protection_bit = (header >> 16) & 0x1
    bitrate_idx = (header >> 12) & 0xF
    sample_rate_idx = (header >> 10) & 0x3
    padding_bit = (header >> 9) & 0x1
    channel_mode = (header >> 6) & 0x3

    if sync != 0x7FF or layer_id != 0x1:
        raise ValueError("expected MPEG Layer III frame")

    if version_id == 0x3:
        version_key = "mpeg1"
    elif version_id == 0x2:
        version_key = "mpeg2"
    elif version_id == 0x0:
        version_key = "mpeg2.5"
    else:
        raise ValueError("reserved MPEG version")

    bitrate_key = "mpeg1" if version_key == "mpeg1" else "mpeg2"
    bitrate_kbps = BITRATE_TABLE[(bitrate_key, "layer3")][bitrate_idx]
    sample_rate = SAMPLE_RATE_TABLE[version_key][sample_rate_idx]
    if bitrate_kbps is None or sample_rate is None:
        raise ValueError("unsupported bitrate/sample-rate combination")

    slot_multiplier = 144 if version_key == "mpeg1" else 72
    frame_size = (slot_multiplier * bitrate_kbps * 1000) // sample_rate + padding_bit

    is_mono = channel_mode == 0x3
    if version_key == "mpeg1":
        side_info_size = 17 if is_mono else 32
    else:
        side_info_size = 9 if is_mono else 17
    crc_bytes = 0 if protection_bit else 2

    return FrameInfo(
        frame_size=frame_size,
        tag_offset=4 + crc_bytes + side_info_size,
        has_crc=not bool(protection_bit),
        mpeg_version=version_key,
        channel_mode="mono" if is_mono else "stereo",
    )


def patch_vbr_header(
    source: bytes,
    signature: bytes,
    flags: int,
    output_length: int | None = None,
) -> tuple[bytes, FrameInfo]:
    info = parse_first_frame(source)
    frame_length = info.frame_size if output_length is None else min(len(source), max(info.frame_size, output_length))
    frame = bytearray(source[:frame_length])
    tag = info.tag_offset
    if len(frame) < tag + 12:
        raise ValueError("frame too short to patch Xing/Info header")

    for i in range(tag, len(frame)):
        frame[i] = 0

    frame[tag : tag + 4] = signature
    frame[tag + 4 : tag + 8] = b"\x00\x00\x00" + bytes([flags])
    frame[tag + 8 : tag + 12] = (1).to_bytes(4, "big")

    if flags & 0x02 and tag + 16 <= len(frame):
        frame[tag + 12 : tag + 16] = len(frame).to_bytes(4, "big")

    if output_length is None:
        output_length = frame_length

    return bytes(frame[:output_length]), info


def write_file(path: Path, data: bytes) -> None:
    path.write_bytes(data)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    GENERATED_DIR.mkdir(parents=True, exist_ok=True)

    valid_cbr = GENERATED_DIR / "valid_cbr_128.mp3"
    valid_vbr = GENERATED_DIR / "valid_vbr_q4.mp3"
    valid_lowrate = GENERATED_DIR / "valid_lowrate_32.mp3"
    valid_lowrate_info = GENERATED_DIR / "valid_lowrate_info.mp3"

    generate_mp3(valid_cbr, ["-b:a", "128k", "-write_xing", "0"])
    generate_mp3(valid_vbr, ["-q:a", "4", "-write_xing", "1"])
    generate_mp3(valid_lowrate, ["-b:a", "32k", "-write_xing", "0"])
    generate_mp3(valid_lowrate_info, ["-b:a", "32k", "-write_xing", "1"])

    lowrate_bytes = valid_lowrate.read_bytes()
    lowrate_info_bytes = valid_lowrate_info.read_bytes()
    vbr_bytes = valid_vbr.read_bytes()

    issue_xing_data, lowrate_frame = patch_vbr_header(lowrate_bytes, b"Xing", 0x0F)
    issue_info_data, _ = patch_vbr_header(lowrate_bytes, b"Info", 0x0F)
    toc_only_data, _ = patch_vbr_header(lowrate_bytes, b"Xing", 0x05, output_length=120)

    truncated_tail_vbr = vbr_bytes[:-128]
    truncated_first_frame = lowrate_bytes[:80]
    truncated_lowrate_info = lowrate_info_bytes[:96]

    write_file(CORPUS_DIR / "truncated_tail_vbr.mp3", truncated_tail_vbr)
    write_file(CORPUS_DIR / "truncated_first_frame_lowrate_80.mp3", truncated_first_frame)
    write_file(CORPUS_DIR / "truncated_lowrate_info_96.mp3", truncated_lowrate_info)
    write_file(CORPUS_DIR / "minimp3_issue134_xing_all_flags.mp3", issue_xing_data)
    write_file(CORPUS_DIR / "minimp3_issue134_info_all_flags.mp3", issue_info_data)
    write_file(CORPUS_DIR / "forged_xing_toc_only_120.mp3", toc_only_data)

    rows = [
        (
            valid_cbr.relative_to(ROOT).as_posix(),
            "valid",
            "cbr",
            "128 kbps CBR baseline without Xing/Info tag",
        ),
        (
            valid_vbr.relative_to(ROOT).as_posix(),
            "valid",
            "vbr",
            "VBR baseline with ffmpeg/libmp3lame Xing tag",
        ),
        (
            valid_lowrate.relative_to(ROOT).as_posix(),
            "valid",
            "lowrate",
            f"32 kbps low-bitrate baseline, first frame size {lowrate_frame.frame_size} bytes",
        ),
        (
            valid_lowrate_info.relative_to(ROOT).as_posix(),
            "valid",
            "lowrate_info",
            "32 kbps baseline with ffmpeg-generated Info/Xing metadata path",
        ),
        (
            "corpus/truncated_tail_vbr.mp3",
            "malformed",
            "truncated_tail",
            "Valid VBR file truncated at tail by 128 bytes",
        ),
        (
            "corpus/truncated_first_frame_lowrate_80.mp3",
            "malformed",
            "truncated_first_frame",
            "Low-bitrate file cut to 80 bytes inside the first frame",
        ),
        (
            "corpus/truncated_lowrate_info_96.mp3",
            "malformed",
            "truncated_info",
            "Metadata-bearing low-bitrate file truncated to 96 bytes",
        ),
        (
            "corpus/minimp3_issue134_xing_all_flags.mp3",
            "malformed",
            "forged_xing_all_flags",
            f"Targeted issue #134 regression: forged Xing + flags=0x0F at tag offset {lowrate_frame.tag_offset}",
        ),
        (
            "corpus/minimp3_issue134_info_all_flags.mp3",
            "malformed",
            "forged_info_all_flags",
            f"Targeted issue #134 regression: forged Info + flags=0x0F at tag offset {lowrate_frame.tag_offset}",
        ),
        (
            "corpus/forged_xing_toc_only_120.mp3",
            "malformed",
            "forged_xing_toc_only",
            "Forged Xing path with FRAMES+TOC flags and 120-byte allocation",
        ),
    ]

    with MANIFEST_PATH.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, delimiter="\t")
        writer.writerow(["path", "kind", "class", "size_bytes", "sha256", "notes"])
        for rel_path, kind, issue_class, notes in rows:
            file_path = ROOT / rel_path
            writer.writerow(
                [
                    rel_path,
                    kind,
                    issue_class,
                    file_path.stat().st_size,
                    sha256(file_path),
                    notes,
                ]
            )

    print(f"generated {len(rows)} corpus entries into {CORPUS_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
