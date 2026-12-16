"""Command-line interface for the kiseki-lang (轨言轨语) generator."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from kiseki_core import (
    ENGINE_MODES,
    LEVEL_ORDER,
    LLM_OUTPUT_LANGS,
    LLM_PROTOCOLS,
    SCENE_ORDER,
    SCENES,
    KisekiEngine,
    fetch_models,
    find_working_model,
    load_config,
    test_connection,
    test_generation,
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
        help="等同于 --mode llm_with_fallback（尝试 AI，失败自动降级规则）",
    )
    parser.add_argument(
        "--mode",
        choices=list(ENGINE_MODES),
        default=None,
        help="运行模式: local(纯规则) | llm_with_fallback(AI优先降级规则) | llm_only(纯AI不降级)",
    )
    parser.add_argument(
        "--provider",
        choices=list(LLM_PROTOCOLS),
        default=None,
        help="AI 接口协议: auto | openai_compat | anthropic | gemini",
    )
    parser.add_argument(
        "--lang",
        choices=list(LLM_OUTPUT_LANGS),
        default=None,
        help="AI 输出语言: zh(中文轨语防日漂) | ja(纯日文轨语)",
    )
    parser.add_argument(
        "--list-models",
        action="store_true",
        help="联网查询当前配置 API 可用的模型列表",
    )
    parser.add_argument(
        "--test-conn",
        action="store_true",
        help="测试当前配置 AI 接口的连通性与认证",
    )
    parser.add_argument(
        "--probe-model",
        action="store_true",
        help="自动探测并锁定当前 Key 下真正可用的对话模型",
    )
    parser.add_argument(
        "--test-gen",
        action="store_true",
        help="运行一次 AI 轨言轨语实测生成并报告耗时",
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
    if args.provider is not None:
        cfg.llm_provider = args.provider
    if args.lang is not None:
        cfg.llm_output_lang = args.lang
    if args.mode is not None:
        cfg.engine_mode = args.mode
    elif args.llm:
        cfg.engine_mode = "llm_with_fallback"

    if args.list_models:
        ml = fetch_models(
            base_url=cfg.llm_base_url,
            api_key=cfg.llm_api_key,
            provider=cfg.llm_provider,
            timeout=cfg.llm_timeout,
        )
        if not ml.ok:
            print(f"查询模型失败: {ml.error}", file=sys.stderr)
            return 1
        extra = f"，已过滤 {ml.filtered_non_chat} 个绘图/视频模型" if ml.filtered_non_chat else ""
        note = f" ({ml.source_note})" if ml.source_note else ""
        print(f"共查询到 {len(ml.models)} 个可用对话模型 ({ml.latency_ms}ms{extra}){note}:")
        for m in ml.models:
            print(f"  - {m}")
        return 0

    if args.test_conn:
        ct = test_connection(
            base_url=cfg.llm_base_url,
            api_key=cfg.llm_api_key,
            model=cfg.llm_model,
            provider=cfg.llm_provider,
            timeout=cfg.llm_timeout,
        )
        if not ct.ok:
            print(f"连通性测试失败: {ct.error}", file=sys.stderr)
            return 1
        print(ct.message)
        return 0

    if args.probe_model:
        pr = find_working_model(
            base_url=cfg.llm_base_url,
            api_key=cfg.llm_api_key,
            provider=cfg.llm_provider,
            timeout=min(10.0, float(cfg.llm_timeout or 10.0)),
        )
        if not pr.ok:
            print(f"自动探测失败: {pr.error}", file=sys.stderr)
            return 1
        print(pr.message)
        return 0

    if args.test_gen:
        sample = " ".join(args.text) if args.text else "让产品部和工程部下周把方案定下来。"
        gt = test_generation(
            sample,
            base_url=cfg.llm_base_url,
            api_key=cfg.llm_api_key,
            model=cfg.llm_model,
            provider=cfg.llm_provider,
            output_lang=cfg.llm_output_lang,
            level=cfg.level,
            scene=cfg.scene,
            allow_japanese=cfg.allow_japanese,
            enable_roll_call=cfg.enable_roll_call,
            preserve_chat_tokens=cfg.preserve_chat_tokens,
            timeout=cfg.llm_timeout,
        )
        if not gt.ok:
            print(f"生成测试失败 ({gt.latency_ms}ms): {gt.error}", file=sys.stderr)
            return 1
        route_label = gt.route_used or gt.provider
        print(f"[生成测试通过 · {gt.latency_ms}ms · {route_label}/{gt.model}]")
        print(gt.output)
        return 0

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
        force_mode=cfg.engine_mode,
    )

    if res.mode == "llm_error":
        print(f"纯 AI 模式失败（未降级）: {res.error}", file=sys.stderr)
        return 1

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
