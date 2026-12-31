#!/usr/bin/env python3
"""Build a pinned, independently configured WLED image; never flash hardware."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
WORK = ROOT / ".build-r4"
SOURCE = WORK / "wled-source"
CORE = WORK / "platformio-core"
VENV = WORK / "venv"
LOGS = ROOT / "logs"
OVERLAY = ROOT / "platformio_override.ini"
PATCH = ROOT / "pj-network-persistence.patch"
LED_PATCH = ROOT / "pj-led-persistence.patch"
RMT_PATCH = ROOT / "pj-neopixelbus-rmt.patch"
NPB_REL = Path("src/internal/methods/ESP/ESP32/NeoEsp32RmtXMethod.h")
NPB_COMMIT = "76afe832f74b0738a3fa1bba0caf389ade9e7693"
NPB_ORIGINAL_SHA = "873f04f31542043993106dddc483e42adbc7d30cb12198645354c46dbf097ee6"
NPB_PATCHED_SHA = "82cb0c62e5936f755156dce84eaba10f0192f755bff919831ca29f5ba7a44c70"
URL = "https://github.com/coliniuliano/WLED.git"
COMMIT = "8afcb4a099356df251f650e0b9dc170b30e101ff"
TARGET = "pj_waveshare_s3_eth"
BASE = "PJ-WLED-Waveshare-S3-ETH-R4"
PIO_VERSION = "6.1.19"
ESPTOOL_VERSION = "4.8.1"
FLASH_BYTES = 16 * 1024 * 1024
CHIP_ID_ESP32S3 = 9
PART_STRUCT = struct.Struct("<HBBII16sI")
APP_OFFSET = 0x10000
PART_OFFSET = 0x8000
BOOT_APP_OFFSET = 0xE000


def fail(message: str) -> None:
    raise RuntimeError(message)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stamp() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%SZ")


def run(argv, *, cwd=ROOT, env=None) -> None:
    argv = [str(x) for x in argv]
    LOGS.mkdir(exist_ok=True)
    label = "$ " + subprocess.list2cmdline(argv)
    print(label, flush=True)
    with (LOGS / "build.log").open("a", encoding="utf-8") as log:
        log.write("\n" + label + "\n")
        log.flush()
        with subprocess.Popen(
            argv, cwd=cwd, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace"
        ) as process:
            assert process.stdout is not None
            for line in process.stdout:
                print(line, end="", flush=True)
                log.write(line)
                log.flush()
            code = process.wait()
        if code != 0:
            fail(f"Command failed ({code}): {label}; see logs/build.log")


def capture(argv, *, cwd=ROOT, env=None) -> str:
    return subprocess.check_output(
        [str(x) for x in argv], cwd=cwd, env=env, text=True,
        encoding="utf-8", errors="replace"
    ).strip()


def require_tool(name: str) -> str:
    exe = shutil.which(name)
    if not exe:
        fail(f"{name} fehlt im PATH. Siehe README.md.")
    return exe


def validate_overlay() -> None:
    text = OVERLAY.read_text(encoding="utf-8")
    required = [
        f"[env:{TARGET}]", "extends = env:esp32s3dev_16MB_opi",
        "board_build.arduino.memory_type = qio_opi",
        "board_upload.flash_size = 16MB",
        "board_build.partitions = ${esp32.extreme_partitions}",
        "WLED_USE_ETHERNET", "WLED_ETH_DEFAULT=16",
        "WLED_ETH_SPI_MISO=12", "WLED_ETH_SPI_MOSI=11", "WLED_ETH_SPI_SCLK=13",
        "WLED_ETH_SPI_CS=14", "WLED_ETH_SPI_IRQ=10", "WLED_ETH_SPI_RST=9",
        "WLED_ETH_SPI_HOST=SPI2_HOST", "WLED_ETH_SPI_FREQ_MHZ=20",
        "DATA_PINS=2", "BTNPIN=-1", "RLYPIN=-1"
    ]
    for item in required:
        if item not in text:
            fail(f"Missing target setting in overlay: {item}")
    if "WLED_DEBUG_HOST" in text or "-D WLED_DEBUG\n" in text:
        fail("Release profile must not broadcast debugging data.")


def validate_image(data: bytes, label: str) -> None:
    if len(data) < 24 or data[0] != 0xE9:
        fail(f"{label}: not an ESP image.")
    chip = struct.unpack_from("<H", data, 12)[0]
    if chip != CHIP_ID_ESP32S3:
        fail(f"{label}: image is for chip ID {chip}, not ESP32-S3 (9).")


def partitions(data: bytes) -> list[dict]:
    out = []
    for pos in range(0, len(data) - PART_STRUCT.size + 1, PART_STRUCT.size):
        chunk = data[pos:pos + PART_STRUCT.size]
        magic, typ, subtype, offset, size, raw_name, flags = PART_STRUCT.unpack(chunk)
        if magic in (0xFFFF, 0xEBEB):
            break
        if magic != 0x50AA:
            fail(f"Invalid partition-table magic {magic:#x} at entry {pos // 32}")
        if size == 0 or offset < 0x9000 or offset + size > FLASH_BYTES:
            fail("Partition outside 16MB flash.")
        out.append({
            "name": raw_name.split(b"\0", 1)[0].decode("ascii"),
            "type": typ, "subtype": subtype, "offset": offset,
            "size": size, "flags": flags,
        })
    if not out:
        fail("No partition table entries")
    ordered = sorted(out, key=lambda x: x["offset"])
    for left, right in zip(ordered, ordered[1:]):
        if left["offset"] + left["size"] > right["offset"]:
            fail(f"Overlapping partitions {left['name']} and {right['name']}")
    return out


def check_target_layout(table: list[dict], app_size: int) -> None:
    by_name = {part["name"]: part for part in table}
    expected = {
        "nvs": (0x9000, 0x5000, 1, 2),
        "otadata": (0xE000, 0x2000, 1, 0),
        "app0": (0x10000, 0x300000, 0, 0x10),
        "app1": (0x310000, 0x300000, 0, 0x11),
        "spiffs": (0x610000, 0x9E0000, 1, 0x82),
    }
    for name, match in expected.items():
        p = by_name.get(name)
        if not p or (p["offset"], p["size"], p["type"], p["subtype"]) != match:
            fail(f"Unexpected {name} partition: {p}")
    if app_size > min(by_name["app0"]["size"], by_name["app1"]["size"]):
        fail("Application image cannot fit both OTA slots.")


def verify_merged(full: bytes, bootloader: bytes, table: bytes,
                  boot_app: bytes, app: bytes) -> None:
    validate_image(full, "FULL")
    # merge_bin can legitimately rewrite the bootloader SPI header and digest.
    if len(full) > FLASH_BYTES or len(full) < APP_OFFSET + len(app):
        fail("Unexpected merged image length")
    if len(bootloader) > PART_OFFSET:
        fail("Bootloader overlaps partition table.")
    if PART_OFFSET + len(table) > 0x9000:
        fail("Partition table overlaps NVS.")
    if BOOT_APP_OFFSET + len(boot_app) > APP_OFFSET:
        fail("boot_app0 overlaps APP.")
    expected_blocks = (
        (PART_OFFSET, table, "partition table"),
        (BOOT_APP_OFFSET, boot_app, "boot_app0"),
        (APP_OFFSET, app, "application"),
    )
    for offset, contents, name in expected_blocks:
        if full[offset:offset + len(contents)] != contents:
            fail(f"Merged image {name} differs from source.")


def self_test() -> None:
    validate_overlay()
    assert PATCH.is_file() and "pjNetworkRebootAfterSave" in PATCH.read_text(encoding="utf-8")
    assert "pjLedSavePhase" in LED_PATCH.read_text(encoding="utf-8")
    assert "config.mem_block_symbols = 96;" in RMT_PATCH.read_text(encoding="utf-8")
    assert 2 * 96 == 4 * 48 == 192  # Two S3 TX outputs, two hardware blocks each
    # Synthetic data stays in memory; no fake downloadable firmware is created.
    def fake_image() -> bytes:
        b = bytearray(128)
        b[0] = 0xE9
        struct.pack_into("<H", b, 12, CHIP_ID_ESP32S3)
        return bytes(b)

    def partition_entry(name, typ, sub, off, size):
        return PART_STRUCT.pack(0x50AA, typ, sub, off, size, name.encode(), 0)

    table = b"".join([
        partition_entry("nvs", 1, 2, 0x9000, 0x5000),
        partition_entry("otadata", 1, 0, 0xE000, 0x2000),
        partition_entry("app0", 0, 0x10, 0x10000, 0x300000),
        partition_entry("app1", 0, 0x11, 0x310000, 0x300000),
        partition_entry("spiffs", 1, 0x82, 0x610000, 0x9E0000),
        partition_entry("coredump", 1, 3, 0xFF0000, 0x10000),
    ]) + b"\xFF" * PART_STRUCT.size
    bootloader = app = fake_image()
    boot_app = b"\xFF" * 8192
    merged = bytearray(b"\xFF" * (APP_OFFSET + len(app)))
    merged[:len(bootloader)] = bootloader
    merged[PART_OFFSET:PART_OFFSET + len(table)] = table
    merged[BOOT_APP_OFFSET:BOOT_APP_OFFSET + len(boot_app)] = boot_app
    merged[APP_OFFSET:APP_OFFSET + len(app)] = app
    check_target_layout(partitions(table), len(app))
    verify_merged(bytes(merged), bootloader, table, boot_app, app)
    for check in (
        lambda: validate_image(b"not an image", "negative"),
        lambda: check_target_layout(partitions(table), 0x300001),
        lambda: verify_merged(bytes(merged[:-1]), bootloader, table, boot_app, app),
    ):
        try:
            check()
        except RuntimeError:
            pass
        else:
            fail("Negative control unexpectedly passed")
    print("SELF-TEST PASS: target profile, flash layout, merged-image and negative controls.")


def checkout(git: str) -> None:
    SOURCE.mkdir(parents=True, exist_ok=True)
    if not (SOURCE / ".git").is_dir():
        if any(SOURCE.iterdir()):
            fail("Existing source folder is not an empty directory or our Git checkout.")
        run([git, "init"], cwd=SOURCE)
        run([git, "config", "core.longpaths", "true"], cwd=SOURCE)
        run([git, "remote", "add", "origin", URL], cwd=SOURCE)
    if capture([git, "remote", "get-url", "origin"], cwd=SOURCE) != URL:
        fail("Unexpected upstream URL in build checkout.")
    try:
        current = capture([git, "rev-parse", "HEAD"], cwd=SOURCE)
    except subprocess.CalledProcessError:
        current = ""
    if current and current != COMMIT:
        fail(f"Existing checkout has unexpected commit {current}; move .build aside.")
    if not current:
        run([git, "fetch", "--depth", "1", "origin", COMMIT], cwd=SOURCE)
        run([git, "checkout", "--detach", "FETCH_HEAD"], cwd=SOURCE)
    if capture([git, "rev-parse", "HEAD"], cwd=SOURCE) != COMMIT:
        fail("Source identity mismatch.")
    if capture([git, "status", "--porcelain", "--untracked-files=no"], cwd=SOURCE):
        # Permit a repeat build only if reversing the exact patch leaves a clean tree.
        for patch in (LED_PATCH, PATCH):
            run([git, "apply", "--reverse", "--check", patch], cwd=SOURCE)
            run([git, "apply", "--reverse", patch], cwd=SOURCE)
        if capture([git, "status", "--porcelain", "--untracked-files=no"], cwd=SOURCE):
            fail("Tracked source has unexpected edits; refusing to build.")

    # R2 patch stays byte-identical; R3 LED patch is applied on top.
    for patch in (PATCH, LED_PATCH):
        run([git, "apply", "--check", patch], cwd=SOURCE)
        run([git, "apply", patch], cwd=SOURCE)

    source_override = SOURCE / "platformio_override.ini"
    if source_override.exists() and source_override.read_bytes() != OVERLAY.read_bytes():
        fail("Unexpected existing override; move .build aside.")
    shutil.copyfile(OVERLAY, source_override)
    # Verify the pinned checkout exposes the expected native ETH integration.
    hdr = (SOURCE / "wled00" / "wled_ethernet.h").read_text(encoding="utf-8")
    const = (SOURCE / "wled00" / "const.h").read_text(encoding="utf-8")
    for marker in ["WLED_ETH_HAS_SPI", "WLED_ETH_SPI_MISO", "WLED_ETH_SPI_FREQ_MHZ"]:
        if marker not in hdr:
            fail(f"Missing expected fork feature: {marker}")
    import re
    if not re.search(r"#define\s+WLED_ETH_W5500\s+16\b", const):
        fail("W5500 enum mismatch.")


def setup_venv() -> Path:
    python = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        venv.EnvBuilder(with_pip=True).create(VENV)
    run([python, "-m", "pip", "install",
         f"platformio=={PIO_VERSION}", f"esptool=={ESPTOOL_VERSION}"])
    return python


def locate_boot_app() -> Path:
    matches = sorted((CORE / "packages").glob(
        "framework-arduinoespressif32*/tools/partitions/boot_app0.bin"
    ))
    if not matches:
        fail("Cannot find framework boot_app0.bin in isolated PlatformIO installation.")
    if len({sha256(p) for p in matches}) != 1:
        fail("Several different boot_app0.bin files found; refusing guessed choice.")
    return matches[0]


def patch_neopixelbus(git: str) -> Path:
    libdir = SOURCE / ".pio" / "libdeps" / TARGET
    headers = sorted(libdir.glob("*/" + NPB_REL.as_posix()))
    if len(headers) != 1:
        fail(f"Expected exactly one NeoPixelBus Core3 RMT header, found {headers}")
    header = headers[0]
    if sha256(header) == NPB_PATCHED_SHA:
        return header
    if sha256(header) != NPB_ORIGINAL_SHA:
        fail("NeoPixelBus RMT source identity mismatch; refuse to patch unknown dependency.")
    # Apply in a temporary directory outside the surrounding WLED Git worktree
    # (PlatformIO's copied dependency may not have its own .git directory).
    with tempfile.TemporaryDirectory(prefix="pj-npb-r4-") as tmp:
        stage_root = Path(tmp)
        stage_header = stage_root / NPB_REL
        stage_header.parent.mkdir(parents=True)
        shutil.copyfile(header, stage_header)
        run([git, "apply", "--check", RMT_PATCH], cwd=stage_root)
        run([git, "apply", RMT_PATCH], cwd=stage_root)
        if sha256(stage_header) != NPB_PATCHED_SHA:
            fail("NeoPixelBus patched source SHA mismatch.")
        shutil.copyfile(stage_header, header)
    if sha256(header) != NPB_PATCHED_SHA:
        fail("NeoPixelBus installed patch SHA mismatch.")
    return header


def build() -> None:
    if sys.version_info < (3, 10):
        fail("Python >=3.10 required (Python 3.12 recommended).")
    self_test()
    git, node, npm = (require_tool(x) for x in ("git", "node", "npm"))
    node_version = capture([node, "--version"])
    if int(node_version.lstrip("v").split(".", 1)[0]) < 20:
        fail("Node.js >=20 required.")
    WORK.mkdir(exist_ok=True)
    LOGS.mkdir(exist_ok=True)
    (LOGS / "build.log").write_text(
        f"{BASE}\nStarted {stamp()}\nPinned source {COMMIT}\n", encoding="utf-8"
    )
    checkout(git)
    python = setup_venv()
    env = os.environ.copy()
    env["PLATFORMIO_CORE_DIR"] = str(CORE)
    env["PLATFORMIO_SETTING_ENABLE_TELEMETRY"] = "No"
    prefix = [python, "-m", "platformio"]
    run([*prefix, "--version"], env=env)
    run([npm, "ci"], cwd=SOURCE, env=env)
    run([npm, "run", "build"], cwd=SOURCE, env=env)
    run([npm, "test"], cwd=SOURCE, env=env)
    run([*prefix, "pkg", "install", "-e", TARGET], cwd=SOURCE, env=env)
    npb_header = patch_neopixelbus(git)
    run([*prefix, "run", "-e", TARGET], cwd=SOURCE, env=env)
    if sha256(npb_header) != NPB_PATCHED_SHA:
        fail("NeoPixelBus patch did not survive compilation.")

    build_dir = SOURCE / ".pio" / "build" / TARGET
    app_path = build_dir / "firmware.bin"
    boot_path = build_dir / "bootloader.bin"
    part_path = build_dir / "partitions.bin"
    for path in (app_path, boot_path, part_path):
        if not path.is_file() or path.stat().st_size == 0:
            fail(f"Missing build artifact: {path}")
    boot_app = locate_boot_app()
    app, bootloader, table = [p.read_bytes() for p in (app_path, boot_path, part_path)]
    validate_image(app, "OTA")
    validate_image(bootloader, "bootloader")
    layout = partitions(table)
    check_target_layout(layout, len(app))
    esptool = [python, "-m", "esptool", "--chip", "esp32s3"]
    run([*esptool, "image_info", app_path], env=env)
    run([*esptool, "image_info", boot_path], env=env)

    stage = WORK / f"dist-{stamp()}"
    stage.mkdir(exist_ok=False)
    ota = stage / f"{BASE}_OTA.bin"
    full = stage / f"{BASE}_FULL.bin"
    shutil.copyfile(app_path, ota)
    run([
        *esptool, "merge_bin", "-o", full,
        "--flash_mode", "qio", "--flash_freq", "80m", "--flash_size", "16MB",
        "0x0", boot_path, "0x8000", part_path,
        "0xe000", boot_app, "0x10000", app_path,
    ], env=env)
    verify_merged(full.read_bytes(), bootloader, table, boot_app.read_bytes(), app)
    run([*esptool, "image_info", full], env=env)

    manifest = {
        "name": BASE, "source_url": URL, "source_commit": COMMIT,
        "base_wled": json.loads((SOURCE / "package.json").read_text())["version"],
        "platformio": PIO_VERSION, "esptool": ESPTOOL_VERSION,
        "node": node_version, "built_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "target": TARGET, "overlay_sha256": sha256(OVERLAY), "patch_sha256": sha256(PATCH),
        "led_patch_sha256": sha256(LED_PATCH), "rmt_patch_sha256": sha256(RMT_PATCH),
        "neopixelbus_commit": NPB_COMMIT, "neopixelbus_rmt_original_sha256": NPB_ORIGINAL_SHA,
        "neopixelbus_rmt_patched_sha256": NPB_PATCHED_SHA, "rmt_symbols_per_tx_channel": 96,
        "flash_size": FLASH_BYTES, "psram_size": 8 * 1024 * 1024,
        "ethernet_type": 16, "ethernet_driver": "native Arduino/ESP-IDF W5500",
        "ethernet_pins": {"miso": 12, "mosi": 11, "sclk": 13, "cs": 14, "irq": 10, "reset": 9},
        "ethernet_spi_host": "SPI2_HOST", "ethernet_spi_mhz": 20,
        "partitions": layout, "hardware_test": "NOT_PERFORMED",
        "files": [
            {"name": x.name, "bytes": x.stat().st_size, "sha256": sha256(x)}
            for x in (ota, full)
        ],
    }
    (stage / "BUILD-METADATA.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    (stage / "SHA256SUMS.txt").write_text(
        "".join(f"{sha256(x)}  {x.name}\n" for x in (ota, full)), encoding="utf-8"
    )
    shutil.copyfile(ROOT / "README.md", stage / "README.md")
    dist = ROOT / "dist"
    if dist.exists():
        dist.rename(WORK / f"previous-dist-{stamp()}")
    stage.rename(dist)
    print(f"BUILD PASS — validated binaries: {dist}", flush=True)
    print("No hardware has been flashed. Hardware validation is still required.", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="Offline wrapper validation only")
    args = parser.parse_args()
    try:
        if args.self_test:
            self_test()
        else:
            build()
        return 0
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f"BUILD BLOCKED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
