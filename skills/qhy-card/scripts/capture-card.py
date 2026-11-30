#!/usr/bin/env python3
"""Capture a local qhy-card HTML file as a ratio-specific PNG."""

import argparse
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile


CANVASES = {
    "3:4": (1500, 2000),
    "4:3": (2000, 1500),
    "1:1": (1800, 1800),
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "2.35:1": (2350, 1000),
    "3:1": (1800, 600),
    "5:2": (2500, 1000),
}


def find_chrome():
    override = os.environ.get("CHROME_BIN")
    if override:
        browser = shutil.which(override)
        if not browser:
            raise ValueError(f"CHROME_BIN is not executable: {override}")
        return str(Path(browser).resolve())

    for candidate in (
        "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
    ):
        browser = shutil.which(candidate)
        if browser:
            return browser
    raise ValueError("Chrome or Chromium was not found. Set CHROME_BIN to its executable.")


def capture(source, output, size):
    browser = find_chrome()
    width, height = size
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".qhy-card-", dir=output.parent) as directory:
        work = Path(directory)
        screenshot = work / "capture.png"
        result = subprocess.run(
            [
                browser,
                "--headless",
                "--hide-scrollbars",
                "--disable-background-networking",
                "--no-first-run",
                f"--user-data-dir={work / 'profile'}",
                "--force-device-scale-factor=1",
                f"--window-size={width},{height}",
                f"--screenshot={screenshot}",
                source.as_uri(),
            ],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=60,
        )
        if result.returncode or not screenshot.is_file():
            detail = result.stderr.strip() or result.stdout.strip()
            raise ValueError(f"Chrome did not produce a screenshot (exit {result.returncode}). {detail}")

        with screenshot.open("rb") as image:
            header = image.read(24)
        if len(header) != 24 or header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
            raise ValueError("Chrome did not produce a valid PNG header.")
        actual = struct.unpack(">II", header[16:])
        if actual != size:
            raise ValueError(f"Unexpected image size {actual[0]}×{actual[1]}; expected {width}×{height}.")
        screenshot.replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Local HTML file")
    parser.add_argument("output", type=Path, help="Destination PNG file")
    parser.add_argument("ratio", choices=CANVASES, help="Canvas ratio")
    args = parser.parse_args()

    source = args.input.resolve()
    if not source.is_file() or args.input.suffix.lower() not in {".html", ".htm"}:
        parser.error(f"expected an existing local HTML file: {args.input}")
    if args.output.suffix.lower() != ".png":
        parser.error("output filename must end in .png")
    output = args.output.absolute()
    width, height = CANVASES[args.ratio]
    try:
        capture(source, output, (width, height))
    except subprocess.TimeoutExpired:
        parser.exit(1, "Capture failed: Chrome timed out after 60 seconds.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Capture failed: {error}\n")
    print(f"Saved {width}×{height} PNG to {output}")


if __name__ == "__main__":
    main()
