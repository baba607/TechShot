"""Optional free-tool integrations for Tech Shot.

- urlwatch: monitor product/news pages for changes.
- ffmpeg-normalize: consistent loudness across reels.
- auto-editor: available as a manual command only.  It is deliberately NOT
  wired into the automatic voice trim: on 2026-11-24 it replaced the second
  half of Kokoro chunks with digital silence.  The stdlib trim in src/trim.py
  remains the production path.
"""

import shutil
import subprocess
from pathlib import Path


def urlwatch_command(urls_file, cache_file, config_file=None):
    cmd = ["urlwatch", "--urls", str(urls_file), "--cache", str(cache_file)]
    if config_file:
        cmd += ["--config", str(config_file)]
    return cmd


def run_urlwatch(urls_file, cache_file, config_file=None):
    if shutil.which("urlwatch") is None:
        raise RuntimeError("urlwatch is not installed. Run: pip install urlwatch")
    urls_file = Path(urls_file)
    if not urls_file.exists():
        raise FileNotFoundError(
            f"{urls_file} not found. Copy watch/urls.yaml.example to "
            "watch/urls.yaml and add the pages to monitor."
        )
    Path(cache_file).parent.mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        urlwatch_command(urls_file, cache_file, config_file), check=False
    ).returncode


def normalize_command(input_path, output_path, target_level=-16.0):
    return [
        "ffmpeg-normalize", str(input_path), "-o", str(output_path),
        "--force", "--quiet", "--normalization-type", "ebu",
        "--target-level", str(target_level),
    ]


def normalize_audio(input_path, output_path, target_level=-16.0):
    """Normalise loudness with ffmpeg-normalize. Fail-safe: False on error."""
    if shutil.which("ffmpeg-normalize") is None:
        print("[loudness] ffmpeg-normalize not installed — keeping original.")
        return False
    try:
        subprocess.run(
            normalize_command(input_path, output_path, target_level),
            check=True, capture_output=True, text=True,
        )
        return Path(output_path).exists()
    except Exception as exc:
        print(f"[loudness] WARNING: normalization failed ({exc}) — original kept.")
        return False


def auto_editor_command(input_path, output_path):
    return [
        "auto-editor", str(input_path), "--output", str(output_path),
        "--margin", "0.15s", "--no-open",
    ]


def run_auto_editor(input_path, output_path):
    """Manual silence trim. Never used automatically (see module docstring)."""
    if shutil.which("auto-editor") is None:
        raise RuntimeError(
            "auto-editor is not installed. Run: pip install -r requirements-optional.txt"
        )
    return subprocess.run(
        auto_editor_command(input_path, output_path), check=False
    ).returncode
