"""Command-line interface for the SCP-2565 semantic infection engine."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from alison_core import AlisonEngine, LEVEL_ORDER, LEVELS, load_config


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    if hasattr(sys.stdin, "reconfigure"):
        try:
            sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _read_clipboard() -> str:
    try:
        import win32clipboard  # type: ignore
        import win32con  # type: ignore

        win32clipboard.OpenClipboard()
        try:
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                data = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
                return str(data or "")
            return ""
        finally:
            win32clipboard.CloseClipboard()
    except ImportError:
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        try:
            return root.clipboard_get()
        except tk.TclError:
            return ""
        finally:
            root.destroy()


def _write_clipboard(text: str) -> None:
    try:
        import win32clipboard  # type: ignore
        import win32con  # type: ignore

        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
        finally:
            win32clipboard.CloseClipboard()
    except ImportError:
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        try:
            root.clipboard_clear()
            root.clipboard_append(text)
            root.update()
        finally:
            root.destroy()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="alison_cli",
        description="SCP-2565 (艾莉森·埃尔卡特) 语义替代命令行工具",
    )
    parser.add_argument(
        "text",
        nargs="*",
        help="要感染的文本内容；留空则从标准输入读取（或使用 -f / --clip）",
    )
    parser.add_argument(
        "-t",
        "--target",
        default=None,
        help="宿主词（默认读取 config.json 或 '艾莉森·埃尔卡特'）",
    )
    parser.add_argument(
        "-l",
        "--level",
        choices=list(LEVEL_ORDER),
        default=None,
        help="收容失效等级: mild | standard | ae_class",
    )
    parser.add_argument(
        "-r",
        "--intensity",
        type=float,
        default=None,
        help="覆盖感染强度 (0.0 ~ 1.0)",
    )
    parser.add_argument(
        "--no-progressive",
        action="store_true",
        help="关闭渐进感染（关闭后全文使用统一概率）",
    )
    parser.add_argument(
        "--no-sticky",
        action="store_true",
        help="关闭概念一致性同化（同词不再保证一起替换）",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="随机种子，便于复现结果",
    )
    parser.add_argument(
        "-f",
        "--file",
        type=Path,
        default=None,
        help="从 UTF-8 文本文件读取内容",
    )
    parser.add_argument(
        "--clip",
        action="store_true",
        help="直接读取并原地替换 Windows 剪贴板中的文本",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)

    cfg = load_config()
    target = (args.target or cfg.target).strip() or cfg.target
    level = args.level or cfg.level
    if args.intensity is not None:
        intensity = max(0.0, min(1.0, float(args.intensity)))
    elif args.level is not None and args.level != cfg.level:
        intensity = float(LEVELS[args.level]["default_intensity"])
    else:
        intensity = cfg.intensity

    progressive = not args.no_progressive if args.no_progressive else cfg.progressive
    sticky = not args.no_sticky if args.no_sticky else cfg.sticky_infection

    if args.clip:
        source_text = _read_clipboard()
        if not source_text:
            print("剪贴板中没有文本内容。", file=sys.stderr)
            return 1
    elif args.file is not None:
        source_text = args.file.read_text(encoding="utf-8")
    elif args.text:
        source_text = " ".join(args.text)
    elif not sys.stdin.isatty():
        source_text = sys.stdin.read()
    else:
        parser.print_help()
        return 0

    engine = AlisonEngine()
    res = engine.infect(
        source_text,
        target=target,
        level=level,
        intensity=intensity,
        progressive=progressive,
        sticky_infection=sticky,
        preserve_chat_tokens=cfg.preserve_chat_tokens,
        avoid_excessive_repeat=cfg.avoid_excessive_repeat,
        seed=args.seed,
    )

    if args.clip:
        _write_clipboard(res.infected)
    print(res.infected)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
