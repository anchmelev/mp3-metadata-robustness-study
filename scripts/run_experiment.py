#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = ROOT / "build"
RESULTS_DIR = ROOT / "results"
RAW_DIR = RESULTS_DIR / "raw"
MANIFEST_PATH = ROOT / "corpus" / "manifest.tsv"

SANITIZERS = {
    "asan": {
        "cflags": ["-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=address"],
        "ldflags": ["-fsanitize=address"],
    },
    "ubsan": {
        "cflags": ["-O1", "-g", "-fno-omit-frame-pointer", "-fsanitize=undefined"],
        "ldflags": ["-fsanitize=undefined"],
    },
}


def run(cmd: list[str], cwd: Path = ROOT, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=cwd,
        check=check,
        text=True,
        capture_output=True,
    )


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def configure_libmad(sanitizer: str) -> Path:
    build_dir = BUILD_DIR / f"libmad-{sanitizer}-plain"
    ensure_dir(build_dir)
    if not (build_dir / "Makefile").exists():
        config = SANITIZERS[sanitizer]
        cmd = [
            str(ROOT / "third_party" / "libmad-0.15.1b" / "configure"),
            "CC=clang",
            f"CFLAGS={' '.join(config['cflags'] + ['-Wno-error=implicit-function-declaration'])}",
            f"LDFLAGS={' '.join(config['ldflags'])}",
            "--disable-shared",
            "--enable-static",
            "--enable-fpm=64bit",
            "--disable-aso",
            "--build=arm-apple-darwin",
            "--host=arm-apple-darwin",
        ]
        run(cmd, cwd=build_dir)
    run(["make", "-j4"], cwd=build_dir)
    return build_dir


def build_harnesses() -> dict[str, dict[str, Path]]:
    built: dict[str, dict[str, Path]] = {}
    for sanitizer, config in SANITIZERS.items():
        out_dir = BUILD_DIR / sanitizer
        ensure_dir(out_dir)
        built[sanitizer] = {}

        minimp3_bin = out_dir / "minimp3_harness"
        run(
            [
                "clang",
                "-std=c99",
                *config["cflags"],
                "-Ithird_party/minimp3",
                "harnesses/minimp3_harness.c",
                "-o",
                str(minimp3_bin),
            ]
        )
        built[sanitizer]["minimp3"] = minimp3_bin

        dr_mp3_bin = out_dir / "dr_mp3_harness"
        run(
            [
                "clang",
                "-std=c99",
                *config["cflags"],
                "-Ithird_party/dr_libs",
                "harnesses/dr_mp3_harness.c",
                "-o",
                str(dr_mp3_bin),
            ]
        )
        built[sanitizer]["dr_mp3"] = dr_mp3_bin

        libmad_build = configure_libmad(sanitizer)
        libmad_bin = out_dir / "libmad_harness"
        run(
            [
                "clang",
                "-std=c99",
                *config["cflags"],
                f"-I{libmad_build}",
                "-Ithird_party/libmad-0.15.1b",
                "harnesses/libmad_harness.c",
                str(libmad_build / ".libs" / "libmad.a"),
                *config["ldflags"],
                "-o",
                str(libmad_bin),
            ]
        )
        built[sanitizer]["libmad"] = libmad_bin

    return built


def load_manifest() -> list[dict[str, str]]:
    with MANIFEST_PATH.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def classify(stdout: str, stderr: str, returncode: int, kind: str) -> tuple[str, str, str]:
    combined = f"{stdout}\n{stderr}"
    if "AddressSanitizer" in combined:
        finding = "heap-buffer-overflow" if "heap-buffer-overflow" in combined else "asan"
        return "sanitizer_finding", "asan", finding
    if "runtime error:" in combined or "UndefinedBehaviorSanitizer" in combined:
        return "sanitizer_finding", "ubsan", "undefined-behavior"
    if "status=success" in stdout and returncode == 0:
        if kind == "malformed" and ("samples=0" in stdout or "frames=0" in stdout):
            return "silent_malformed_parse", "none", ""
        behavior = "valid_accept" if kind == "valid" else "malformed_success"
        return behavior, "none", ""
    if "status=reject" in stdout:
        behavior = "safe_reject" if kind == "malformed" else "unexpected_reject"
        return behavior, "none", ""
    return "runtime_error", "none", ""


def main() -> int:
    ensure_dir(RESULTS_DIR)
    ensure_dir(RAW_DIR)

    build_map = build_harnesses()
    manifest = load_manifest()
    rows: list[dict[str, str | int]] = []

    for sanitizer, decoders in build_map.items():
        for decoder, binary in decoders.items():
            decoder_raw_dir = RAW_DIR / sanitizer / decoder
            ensure_dir(decoder_raw_dir)
            for entry in manifest:
                input_path = ROOT / entry["path"]
                result = run([str(binary), str(input_path)], check=False)
                stem = input_path.stem
                (decoder_raw_dir / f"{stem}.stdout.txt").write_text(result.stdout, encoding="utf-8")
                (decoder_raw_dir / f"{stem}.stderr.txt").write_text(result.stderr, encoding="utf-8")
                behavior, finding_source, finding_type = classify(
                    result.stdout, result.stderr, result.returncode, entry["kind"]
                )
                rows.append(
                    {
                        "sanitizer": sanitizer,
                        "decoder": decoder,
                        "input": entry["path"],
                        "kind": entry["kind"],
                        "class": entry["class"],
                        "size_bytes": entry["size_bytes"],
                        "returncode": result.returncode,
                        "behavior": behavior,
                        "finding_source": finding_source,
                        "finding_type": finding_type,
                        "stdout": result.stdout.strip(),
                        "stderr_head": result.stderr.strip().splitlines()[0] if result.stderr.strip() else "",
                    }
                )

    summary_tsv = RESULTS_DIR / "summary.tsv"
    with summary_tsv.open("w", encoding="utf-8", newline="") as fh:
        fieldnames = [
            "sanitizer",
            "decoder",
            "input",
            "kind",
            "class",
            "size_bytes",
            "returncode",
            "behavior",
            "finding_source",
            "finding_type",
            "stdout",
            "stderr_head",
        ]
        writer = csv.DictWriter(fh, fieldnames=fieldnames, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)

    (RESULTS_DIR / "summary.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")

    aggregate: dict[str, dict[str, int]] = {}
    for row in rows:
        key = f"{row['sanitizer']}::{row['decoder']}"
        aggregate.setdefault(key, {})
        aggregate[key][str(row["behavior"])] = aggregate[key].get(str(row["behavior"]), 0) + 1
    (RESULTS_DIR / "aggregate.json").write_text(json.dumps(aggregate, indent=2), encoding="utf-8")

    print(f"wrote {len(rows)} experiment rows to {summary_tsv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
