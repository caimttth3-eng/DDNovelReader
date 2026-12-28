# -*- coding: utf-8 -*-
"""MCP 接口 UI：设置面板入口 + 状态/开关/连接配置弹窗（Mixin）。"""
import json
import os
import queue
import sys
import tkinter as tk

from .i18n import T as _T
from .constants import DEFAULT_UI_THEME, UI_THEMES
from .skin import RoundButton, resolve_palette


class McpMixin:
    # ---------- 初始化与主线程派发 ----------
    def _mcp_init(self):
        """在主窗口初始化末尾调用：创建主线程派发队列，轮询 + 延迟启动 MCP 服务。"""
        self._mcp_ui_queue = queue.Queue()
        self._mcp_server = None
        self._mcp_dialog = None
        try:
            self.root.after(50, self._poll_mcp_ui)
        except Exception:
            pass
        try:
            self.root.after(1500, self._mcp_auto_start)
        except Exception:
            pass

    def _poll_mcp_ui(self):
        """主线程轮询：执行后台 MCP 请求投递过来的 UI/状态操作（绝不从后台线程碰 Tk）。"""
        try:
            while True:
                fn, box, ev = self._mcp_ui_queue.get_nowait()
                try:
                    box["result"] = fn()
                except Exception as e:
                    box["error"] = e
                finally:
                    ev.set()
        except queue.Empty:
            pass
        except Exception:
            pass
        try:
            self.root.after(50, self._poll_mcp_ui)
        except Exception:
            pass

    # ---------- 启停 ----------
    def _mcp_port(self):
        try:
            p = int(self.settings.get("mcp_port", 8932))
        except Exception:
            p = 8932
        return p if 1024 <= p <= 65535 else 8932

    def _mcp_auto_start(self):
        if not bool(self.settings.get("mcp_enabled", True)):
            return
        self._mcp_start()

    def _mcp_start(self):
        srv = getattr(self, "_mcp_server", None)
        try:
            if srv is not None and srv.status().get("state") == "running":
                return True
        except Exception:
            pass
        try:
            from .mcp_server import McpServer
            srv = McpServer(self, port=self._mcp_port())
            ok, msg = srv.start()
            self._mcp_server = srv
            if not ok:
                try:
                    self._flash_status(_T("MCP 服务启动失败：{msg}").format(msg=msg))
                except Exception:
                    pass
            return ok
        except Exception as e:
            try:
                self._flash_status(_T("MCP 服务启动失败：{msg}").format(msg=e))
            except Exception:
                pass
            return False

    def _mcp_stop(self):
        srv = getattr(self, "_mcp_server", None)
        if srv is not None:
            try:
                srv.stop()
            except Exception:
                pass
        self._mcp_server = None

    def _toggle_mcp_enabled(self):
        new = not bool(self.settings.get("mcp_enabled", True))
        self.settings["mcp_enabled"] = new
        try:
            self.storage.set_setting("mcp_enabled", new)
        except Exception:
            pass
        if new:
            self._mcp_start()
        else:
            self._mcp_stop()
        try:
            self._flash_status(_T("MCP 接口已开启") if new else _T("MCP 接口已关闭"))
        except Exception:
            pass
        return new

    # ---------- 配置文本 ----------
    def _mcp_stdio_command(self):
        if getattr(sys, "frozen", False):
            return [sys.executable, "--mcp-stdio"]
        return [sys.executable, "-m", "novelreader.main", "--mcp-stdio"]

    def _mcp_config_http(self):
        port = self._mcp_port()
        try:
            srv = getattr(self, "_mcp_server", None)
            if srv is not None:
                port = srv.status().get("port") or port
        except Exception:
            pass
        return json.dumps({
            "mcpServers": {
                "duoduo-reader": {
                    "type": "http",
                    "url": "http://127.0.0.1:%d/mcp" % port,
                }
            }
        }, ensure_ascii=False, indent=2)

    def _mcp_config_sse(self):
        port = self._mcp_port()
        try:
            srv = getattr(self, "_mcp_server", None)
            if srv is not None:
                port = srv.status().get("port") or port
        except Exception:
            pass
        return json.dumps({
            "mcpServers": {
                "duoduo-reader": {
                    "type": "sse",
                    "url": "http://127.0.0.1:%d/sse" % port,
                }
            }
        }, ensure_ascii=False, indent=2)

    def _mcp_config_stdio(self):
        cmd = self._mcp_stdio_command()
        return json.dumps({
            "mcpServers": {
                "duoduo-reader": {
                    "command": cmd[0],
                    "args": cmd[1:],
                }
            }
        }, ensure_ascii=False, indent=2)


    def _copy_text_clipboard(self, text):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update()
            self._flash_status(_T("已复制到剪贴板"))
            return True
        except Exception:
            return False

    # ---------- 弹窗 ----------
    def _show_mcp_dialog(self):
        """设置 → MCP 接口：显示服务状态、开关与各 AI 客户端的连接配置。"""
        old = getattr(self, "_mcp_dialog", None)
        try:
            if old is not None and old.winfo_exists():
                old.destroy()
        except Exception:
            pass
        name, pal = resolve_palette(self.settings.get("ui_theme", DEFAULT_UI_THEME))
        bg = pal["bg"]
        fg = pal["fg"]
        muted = pal["muted"]
        card = pal["card"]
        border = pal["border"]

        top = tk.Toplevel(self.root)
        self._mcp_dialog = top
        top.title(_T("MCP 接口"))
        top.configure(bg=bg)
        try:
            top.transient(self.root)
        except Exception:
            pass
        frm = tk.Frame(top, bg=bg, padx=18, pady=14)
        frm.pack(fill="both", expand=True)

        tk.Label(frm, text=_T("通用 MCP 接口：任何支持 MCP 的 AI 客户端都可以调用"),
                 bg=bg, fg=fg, font=("微软雅黑", 11, "bold"),
                 wraplength=560, justify="left").pack(anchor="w")
        tk.Label(frm,
                 text=_T("可用于查询书架、阅读进度、章节正文、搜索正文、阅读统计，并控制打开书、跳转与朗读。仅监听本机 127.0.0.1，不对外网开放。"),
                 bg=bg, fg=muted, font=("微软雅黑", 9), wraplength=560,
                 justify="left").pack(anchor="w", pady=(4, 10))

        status_lbl = tk.Label(frm, text="", bg=card, fg=fg,
                              font=("微软雅黑", 10), anchor="w",
                              padx=10, pady=8, wraplength=540, justify="left")
        status_lbl.pack(fill="x")

        btn_row = tk.Frame(frm, bg=bg)
        btn_row.pack(fill="x", pady=(10, 6))
        toggle_btn = RoundButton(btn_row, text="", command=None, kind="normal")
        toggle_btn.pack(side="left", padx=(0, 8))

        def _refresh():
            enabled = bool(self.settings.get("mcp_enabled", True))
            srv = getattr(self, "_mcp_server", None)
            st = srv.status() if srv is not None else {"state": "stopped", "port": self._mcp_port()}
            if st.get("state") == "running":
                port = st.get("port") or self._mcp_port()
                status_lbl.configure(
                    text=_T("服务状态：运行中　HTTP 地址：http://127.0.0.1:{port}/mcp\n旧版 SSE 地址：http://127.0.0.1:{port}/sse　stdio 命令：多多朗读.exe --mcp-stdio").format(port=port),
                    fg="#7ee787")
            elif st.get("state") == "error":
                status_lbl.configure(
                    text=_T("服务状态：未启动（{err}）").format(err=st.get("error") or ""),
                    fg="#ff8fa3")
            else:
                status_lbl.configure(text=_T("服务状态：未启动"), fg=muted)
            toggle_btn.configure(text=_T("MCP 接口：开（点击关闭）") if enabled else _T("MCP 接口：关（点击开启）"))
            try:
                toggle_btn.configure(kind="tab_on" if enabled else "normal")
            except Exception:
                pass

        def _toggle():
            self._toggle_mcp_enabled()
            _refresh()

        toggle_btn.configure(command=_toggle)

        tk.Label(frm, text=_T("① 流式 HTTP（推荐：Cherry Studio / 豆包 / Kimi / 通义等支持远程 MCP 的客户端）"),
                 bg=bg, fg=fg, font=("微软雅黑", 9, "bold"), anchor="w").pack(fill="x", pady=(8, 2))
        http_box = tk.Text(frm, height=8, bg=card, fg=fg, insertbackground=fg,
                           relief="solid", bd=1, highlightthickness=1,
                           highlightbackground=border, font=("Consolas", 9), wrap="none")
        http_box.pack(fill="x")
        http_box.insert("1.0", self._mcp_config_http())
        http_box.configure(state="disabled")

        tk.Label(frm, text=_T("② 旧版 SSE（仅支持 SSE 的客户端）"),
                 bg=bg, fg=fg, font=("微软雅黑", 9, "bold"), anchor="w").pack(fill="x", pady=(8, 2))
        sse_box = tk.Text(frm, height=8, bg=card, fg=fg, insertbackground=fg,
                          relief="solid", bd=1, highlightthickness=1,
                          highlightbackground=border, font=("Consolas", 9), wrap="none")
        sse_box.pack(fill="x")
        sse_box.insert("1.0", self._mcp_config_sse())
        sse_box.configure(state="disabled")

        tk.Label(frm, text=_T("③ stdio 命令行（仅支持 command/args 的客户端；需先打开多多朗读）"),
                 bg=bg, fg=fg, font=("微软雅黑", 9, "bold"), anchor="w").pack(fill="x", pady=(8, 2))
        stdio_box = tk.Text(frm, height=8, bg=card, fg=fg, insertbackground=fg,
                            relief="solid", bd=1, highlightthickness=1,
                            highlightbackground=border, font=("Consolas", 9), wrap="none")
        stdio_box.pack(fill="x")
        stdio_box.insert("1.0", self._mcp_config_stdio())
        stdio_box.configure(state="disabled")

        act = tk.Frame(frm, bg=bg)
        act.pack(fill="x", pady=(10, 0))
        try:
            RoundButton(act, text=_T("复制 HTTP 配置"), kind="normal",
                        command=lambda: self._copy_text_clipboard(self._mcp_config_http()),
                        ).pack(side="left", padx=(0, 8))
            RoundButton(act, text=_T("复制 SSE 配置"), kind="normal",
                        command=lambda: self._copy_text_clipboard(self._mcp_config_sse()),
                        ).pack(side="left", padx=(0, 8))
            RoundButton(act, text=_T("复制 stdio 配置"), kind="normal",
                        command=lambda: self._copy_text_clipboard(self._mcp_config_stdio()),
                        ).pack(side="left", padx=(0, 8))
            RoundButton(act, text=_T("关闭"), kind="normal",
                        command=top.destroy).pack(side="right")
        except Exception:
            pass

        _refresh()
        try:
            top.update_idletasks()
            w = max(620, top.winfo_reqwidth())
            h = max(640, top.winfo_reqheight())
            sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
            w = min(w, sw - 40)
            h = min(h, sh - 60)
            top.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 2)))
        except Exception:
            pass
        return top
