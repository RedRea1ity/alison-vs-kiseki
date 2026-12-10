"""Command-line interface for the kiseki-lang (轨言轨语) generator."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from kiseki_core import (
    LEVEL_ORDER,
    SCENE_ORDER,
    SCENES,
    KisekiEngine,
    load_config,
    transform_auto,
)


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
        prog="kiseki_cli",
        description="Kiseki-Lang (轨言轨语) 命令行生成器 —— 离线规则引擎 + 可选 AI 增强",
    )
    parser.add_argument(
        "text",
        nargs="*",
        help="要轨化的文本；留空则从标准输入读取（或使用 -f / --clip）",
    )
    parser.add_argument(
        "-l",
        "--level",
        choices=list(LEVEL_ORDER),
        default=None,
        help="轨化等级: mild | standard | abyss",
    )
    parser.add_argument(
        "-s",
        "--scene",
        choices=list(SCENE_ORDER),
        default=None,
        help="场景配方: auto | greeting | confrontation | casual | work | brushoff",
    )
    parser.add_argument(
        "--no-roll-call",
        action="store_true",
        help="关闭多方报菜名",
    )
    parser.add_argument(
        "--no-jp",
        action="store_true",
        help="禁用日语感叹词（まさか…… / いや、）",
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
    parser.add_argument(
        "--llm",
        action="store_true",
        help="强制尝试使用 config.json 中的 OpenAI 兼容接口（失败自动回退本地）",
    )
    parser.add_argument(
        "--meta",
        action="store_true",
        help="在标准错误输出场景、命中要素与报菜名信息",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)

    cfg = load_config()
    if args.level is not None:
        cfg.level = args.level
    if args.scene is not None:
        cfg.scene = args.scene
    if args.no_roll_call:
        cfg.enable_roll_call = False
    if args.no_jp:
        cfg.allow_japanese = False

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

    engine = KisekiEngine()
    res = transform_auto(
        source_text,
        engine,
        cfg,
        seed=args.seed,
        force_llm=bool(args.llm),
    )

    if args.clip:
        _write_clipboard(res.transformed)

    if args.meta:
        scene_name = SCENES.get(res.scene, {}).get("short_name", res.scene)
        parties = ", ".join(res.parties) if res.parties else "无"
        elements = " + ".join(res.elements_used) if res.elements_used else "无"
        err_note = f" | fallback_reason={res.error}" if res.error else ""
        print(
            f"[mode={res.mode} | level={res.level} | scene={scene_name} | 要素={elements} | 报菜名={parties}{err_note}]",
            file=sys.stderr,
        )

    print(res.transformed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
