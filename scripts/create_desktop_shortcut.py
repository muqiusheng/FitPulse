"""Generate the FitPulse icon and create a Windows desktop shortcut."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "fitpulse" / "ui" / "assets" / "fitpulse.ico"
ICON_SIZES = (16, 32, 48, 64, 128, 256)
ARGUMENTS = "-m fitpulse"
DESCRIPTION = "FitPulse 个人健身与健康管理系统"


def generate_icon(output: Path) -> None:
    from PIL import Image, ImageDraw

    scale = 16
    image = Image.new("RGBA", (64 * scale, 64 * scale))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((4 * scale, 4 * scale, 60 * scale, 60 * scale),
                           radius=16 * scale, fill="#1F6F5B")
    pulse = [(x * scale, y * scale) for x, y in
             ((12, 34), (22, 34), (28, 18), (36, 46), (42, 34), (52, 34))]
    width = 5 * scale
    draw.line(pulse, fill="white", width=width, joint="curve")
    radius = width // 2
    for x, y in pulse:
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill="white")

    frames = [image.resize((size, size), Image.Resampling.BOX) for size in ICON_SIZES]
    output.parent.mkdir(parents=True, exist_ok=True)
    frames[-1].save(output, sizes=[frame.size for frame in frames], append_images=frames[:-1])


def find_pythonw(root: Path, interpreter: Path) -> Path:
    candidates = [
        interpreter.with_name("pythonw.exe"),
        root / ".venv" / "Scripts" / "pythonw.exe",
        *(repo / ".venv" / "Scripts" / "pythonw.exe" for repo in sorted(root.parent.iterdir())),
    ]
    for candidate in dict.fromkeys(candidates):
        if not candidate.is_file():
            continue
        try:
            result = subprocess.run(
                [str(candidate), "-c", "import PySide6"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            return candidate
    raise FileNotFoundError("找不到可以导入 PySide6 的 pythonw.exe")


def _powershell(command: str, *, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "$ErrorActionPreference = 'Stop'; "
         "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; " + command],
        check=True, capture_output=True, encoding="utf-8", env=env,
    )
    return result.stdout.strip()


def desktop_directory() -> Path:
    directory = _powershell("[Environment]::GetFolderPath('Desktop')")
    if not directory:
        raise FileNotFoundError("找不到 Windows 桌面目录，请使用 --output 指定快捷方式路径")
    return Path(directory)


def create_shortcut(output: Path, pythonw: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    _powershell(
        "$shell = New-Object -ComObject WScript.Shell; "
        "$link = $shell.CreateShortcut($env:FITPULSE_LINK); "
        "$link.TargetPath = $env:FITPULSE_TARGET; "
        "$link.Arguments = $env:FITPULSE_ARGUMENTS; "
        "$link.WorkingDirectory = $env:FITPULSE_WORKDIR; "
        "$link.IconLocation = $env:FITPULSE_ICON; "
        "$link.Description = $env:FITPULSE_DESCRIPTION; "
        "$link.Save()",
        env={
            **os.environ,
            "FITPULSE_LINK": str(output),
            "FITPULSE_TARGET": str(pythonw),
            "FITPULSE_ARGUMENTS": ARGUMENTS,
            "FITPULSE_WORKDIR": str(ROOT),
            "FITPULSE_ICON": f"{ICON},0",
            "FITPULSE_DESCRIPTION": DESCRIPTION,
        },
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="快捷方式路径，默认是桌面上的 FitPulse.lnk")
    parser.add_argument("--dry-run", action="store_true", help="仅打印配置")
    parser.add_argument("--regenerate-icon", action="store_true", help="重新生成 FitPulse 图标")
    args = parser.parse_args(argv)

    # A standalone icon refresh is useful even when no shortcut is needed.
    icon_only = args.regenerate_icon and args.output is None and not args.dry_run
    try:
        if icon_only:
            generate_icon(ICON)
            print(ICON)
            return 0
        output = (args.output or desktop_directory() / "FitPulse.lnk").resolve()
        if output.suffix.lower() != ".lnk":
            parser.error("--output 必须以 .lnk 结尾")
        pythonw = find_pythonw(ROOT, Path(sys.executable))
        if args.dry_run:
            print(f"Output: {output}\nTargetPath: {pythonw}\nArguments: {ARGUMENTS}\n"
                  f"WorkingDirectory: {ROOT}\nIconLocation: {ICON},0\n"
                  f"Description: {DESCRIPTION}")
            return 0
        if args.regenerate_icon or not ICON.is_file():
            generate_icon(ICON)
        create_shortcut(output, pythonw)
        print(output)
        return 0
    except (OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{parser.prog}: {getattr(exc, 'stderr', None) or exc}\n")


if __name__ == "__main__":
    sys.exit(main())
