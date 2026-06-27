"""新插入的 3 个 Tab 实现：待办 / 休息 / 日记。"""
from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
import webbrowser
from tkinter import filedialog, messagebox
from typing import List, Optional

import customtkinter as ctk

from ..core import database as db
from . import theme as th


# ---------------------------------------------------------------------------
# 待办 Tab
# ---------------------------------------------------------------------------
def build_todos_tab(self):
    """在 self.tab_todos 上搭建待办 UI。"""
    top = ctk.CTkFrame(self.tab_todos, fg_color="transparent")
    top.pack(fill="x", padx=16, pady=(12, 4))

    self.var_new_todo = ctk.StringVar()
    entry = ctk.CTkEntry(
        top, textvariable=self.var_new_todo,
        placeholder_text="输入待办，回车添加…",
        height=36, font=th.F_BODY,
        fg_color=th.PALETTE["bg_elevated"],
        border_color=th.PALETTE["border"],
        text_color=th.PALETTE["text"],
    )
    entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
    entry.bind("<Return>", lambda _e: self._on_add_todo())

    ctk.CTkButton(
        top, text="添加", width=72, height=36,
        font=th.F_BUTTON,
        fg_color=th.PALETTE["accent"],
        hover_color="#ff8585",
        command=self._on_add_todo,
    ).pack(side="left")

    # 工具栏
    bar = ctk.CTkFrame(self.tab_todos, fg_color="transparent")
    bar.pack(fill="x", padx=16, pady=(4, 2))
    self.lbl_todo_count = ctk.CTkLabel(
        bar, text="0 项",
        font=th.F_SMALL, text_color=th.PALETTE["text_dim"],
    )
    self.lbl_todo_count.pack(side="left")
    ctk.CTkButton(
        bar, text="清除已完成", width=90, height=26,
        font=th.F_BODY,
        fg_color=th.PALETTE["bg_elevated"],
        border_width=1, border_color=th.PALETTE["border"],
        text_color=th.PALETTE["text"],
        command=self._on_clear_done_todos,
    ).pack(side="right")

    # 滚动列表
    self.todo_scroll = ctk.CTkScrollableFrame(
        self.tab_todos,
        fg_color=th.PALETTE["bg_elevated"],
        corner_radius=10,
    )
    self.todo_scroll.pack(fill="both", expand=True, padx=16, pady=(2, 12))

    # 缓存 checkbox 变量
    self._todo_vars: dict = {}  # id -> (var, row_frame)
    self.refresh_todos()


def refresh_todos(self):
    for w in self.todo_scroll.winfo_children():
        w.destroy()
    self._todo_vars.clear()

    rows = db.list_todos(include_done=True)
    self.lbl_todo_count.configure(
        text=f"{sum(1 for r in rows if not r.done)} / {len(rows)} 项"
    )
    if not rows:
        ctk.CTkLabel(
            self.todo_scroll, text="还没有待办。输入一条开始吧 ✍️",
            font=th.F_BODY, text_color=th.PALETTE["text_dim"],
        ).pack(pady=20)
        return

    for r in rows:
        row = ctk.CTkFrame(self.todo_scroll, fg_color="transparent")
        row.pack(fill="x", padx=4, pady=2)

        var = ctk.BooleanVar(value=bool(r.done))
        ctk.CTkCheckBox(
            row, text="", variable=var, width=24,
            fg_color=th.PALETTE["accent"],
            command=lambda rid=r.id, v=var: self._on_toggle_todo(rid, v),
        ).pack(side="left", padx=(4, 6))

        lbl = ctk.CTkLabel(
            row, text=r.text, font=th.F_BODY,
            text_color=th.PALETTE["text_dim"] if r.done else th.PALETTE["text"],
            anchor="w", wraplength=320,
        )
        lbl.pack(side="left", fill="x", expand=True)
        if r.done:
            # 删除线
            try:
                lbl.configure(font=("Segoe UI", 13, "overstrike"))
            except Exception:
                pass

        ctk.CTkButton(
            row, text="×", width=28, height=28,
            font=th.F_BODY,
            fg_color=th.PALETTE["bg_card"],
            border_width=1, border_color=th.PALETTE["border"],
            text_color=th.PALETTE["text_dim"],
            command=lambda rid=r.id: self._on_delete_todo(rid),
        ).pack(side="right", padx=4)

        self._todo_vars[r.id] = (var, row)


def _on_add_todo(self):
    text = self.var_new_todo.get().strip()
    if not text:
        return
    db.add_todo(text)
    self.var_new_todo.set("")
    self.refresh_todos()


def _on_toggle_todo(self, todo_id: int, var):
    db.toggle_todo(todo_id, bool(var.get()))
    self.refresh_todos()


def _on_delete_todo(self, todo_id: int):
    db.delete_todo(todo_id)
    self.refresh_todos()


def _on_clear_done_todos(self):
    n = db.clear_done_todos()
    if n == 0:
        messagebox.showinfo("提示", "没有已完成项可清除。")
        return
    self.refresh_todos()


# ---------------------------------------------------------------------------
# 休息 Tab —— 条目管理 + 启动
# ---------------------------------------------------------------------------
def build_break_tab(self):
    """在 self.tab_break 上搭建休息板块 UI。"""
    info = ctk.CTkLabel(
        self.tab_break,
        text="休息时的去处：可以是 .exe / .lnk 路径，也可以是 http(s):// 链接。\n"
             "点击条目会直接启动/打开。",
        font=th.F_SMALL, text_color=th.PALETTE["text_dim"],
        justify="left", anchor="w",
    )
    info.pack(fill="x", padx=16, pady=(12, 4))

    # 添加区
    add_box = ctk.CTkFrame(self.tab_break, fg_color=th.PALETTE["bg_elevated"],
                           corner_radius=10)
    add_box.pack(fill="x", padx=16, pady=4)

    self.var_b_title = ctk.StringVar()
    self.var_b_target = ctk.StringVar()
    self.var_b_note = ctk.StringVar()

    def _labeled_entry(parent, label, var, ph, row):
        ctk.CTkLabel(
            parent, text=label, font=th.F_BODY,
            text_color=th.PALETTE["text_dim"], width=60, anchor="e",
        ).grid(row=row, column=0, sticky="e", padx=(8, 6), pady=4)
        e = ctk.CTkEntry(
            parent, textvariable=var, placeholder_text=ph,
            height=30, font=th.F_BODY,
            fg_color=th.PALETTE["bg_card"],
            border_color=th.PALETTE["border"],
            text_color=th.PALETTE["text"],
        )
        e.grid(row=row, column=1, columnspan=2, sticky="ew", padx=(0, 8), pady=4)

    _labeled_entry(add_box, "标题", self.var_b_title, "例如：刷 B 站", 0)
    _labeled_entry(add_box, "目标", self.var_b_target,
                   "C:\\...\\app.exe  或  https://...", 1)
    _labeled_entry(add_box, "备注", self.var_b_note, "可选", 2)

    btn_row = ctk.CTkFrame(add_box, fg_color="transparent")
    btn_row.grid(row=3, column=0, columnspan=3, sticky="ew", padx=8, pady=(4, 8))
    ctk.CTkButton(
        btn_row, text="📁 选 .exe", width=90, height=30,
        font=th.F_BODY,
        fg_color=th.PALETTE["bg_card"],
        border_width=1, border_color=th.PALETTE["border"],
        text_color=th.PALETTE["text"],
        command=self._on_break_pick_file,
    ).pack(side="left", padx=(0, 6))
    ctk.CTkButton(
        btn_row, text="🌐 当作 URL", width=90, height=30,
        font=th.F_BODY,
        fg_color=th.PALETTE["bg_card"],
        border_width=1, border_color=th.PALETTE["border"],
        text_color=th.PALETTE["text"],
        command=self._on_break_use_url,
    ).pack(side="left", padx=6)
    ctk.CTkButton(
        btn_row, text="＋ 添加", width=80, height=30,
        font=th.F_BUTTON,
        fg_color=th.PALETTE["accent"],
        hover_color="#ff8585",
        command=self._on_break_add,
    ).pack(side="right")

    add_box.columnconfigure(1, weight=1)

    # 列表
    self.break_scroll = ctk.CTkScrollableFrame(
        self.tab_break,
        fg_color=th.PALETTE["bg_elevated"],
        corner_radius=10,
    )
    self.break_scroll.pack(fill="both", expand=True, padx=16, pady=(4, 12))

    self.refresh_break_items()


def refresh_break_items(self):
    for w in self.break_scroll.winfo_children():
        w.destroy()

    items = db.list_break_items()
    if not items:
        ctk.CTkLabel(
            self.break_scroll, text="还没有条目。在上方添加一个吧 ☕",
            font=th.F_BODY, text_color=th.PALETTE["text_dim"],
        ).pack(pady=20)
        return

    for it in items:
        is_url = it.target.lower().startswith(("http://", "https://"))
        row = ctk.CTkFrame(self.break_scroll, fg_color=th.PALETTE["bg_card"],
                           corner_radius=10, border_width=1,
                           border_color=th.PALETTE["border"])
        row.pack(fill="x", padx=4, pady=4)

        left = ctk.CTkFrame(row, fg_color="transparent")
        left.pack(side="left", fill="both", expand=True, padx=10, pady=8)

        title = ctk.CTkLabel(
            left, text=it.title, font=th.F_HEADING,
            text_color=th.PALETTE["text"], anchor="w",
        )
        title.pack(fill="x")

        sub_text = it.target + (f"   ·  {it.note}" if it.note else "")
        ctk.CTkLabel(
            left, text=sub_text, font=th.F_SMALL,
            text_color=th.PALETTE["text_dim"], anchor="w",
            wraplength=320,
        ).pack(fill="x")

        # 启动按钮
        ctk.CTkButton(
            row, text="🌐 打开" if is_url else "▶ 启动",
            width=80, height=36, font=th.F_BUTTON,
            fg_color=th.PALETTE["info"],
            hover_color="#7ab6fb",
            text_color="#0a1a30",
            command=lambda t=it.target, tt=it.title: self._on_break_open(t, tt),
        ).pack(side="right", padx=8)

        ctk.CTkButton(
            row, text="×", width=28, height=28,
            font=th.F_BODY,
            fg_color="transparent",
            border_width=1, border_color=th.PALETTE["border"],
            text_color=th.PALETTE["text_dim"],
            command=lambda iid=it.id: self._on_break_delete(iid),
        ).pack(side="right", padx=4)


def _on_break_pick_file(self):
    path = filedialog.askopenfilename(
        title="选择软件可执行文件 / 快捷方式",
        filetypes=[("可执行/快捷", "*.exe *.lnk"), ("所有文件", "*.*")],
    )
    if path:
        self.var_b_target.set(path)
        if not self.var_b_title.get().strip():
            self.var_b_title.set(os.path.splitext(os.path.basename(path))[0])


def _on_break_use_url(self):
    url = self.var_b_target.get().strip()
    if not url:
        url = "https://"
    self.var_b_target.set(url)


def _on_break_add(self):
    title = self.var_b_title.get().strip()
    target = self.var_b_target.get().strip()
    note = self.var_b_note.get().strip()
    if not title or not target:
        messagebox.showwarning("提示", "标题和目标都必须填写。")
        return
    db.add_break_item(title, target, note)
    self.var_b_title.set("")
    self.var_b_target.set("")
    self.var_b_note.set("")
    self.refresh_break_items()


def _on_break_delete(self, item_id: int):
    if not messagebox.askyesno("确认", "删除这个休息条目？"):
        return
    db.delete_break_item(item_id)
    self.refresh_break_items()


def _on_break_open(self, target: str, title: str):
    """
    启动条目。逻辑：
    - 以 http(s):// 开头 → 用系统默认浏览器
    - 是 .lnk → 解析真实目标后用 os.startfile
    - 是 .exe / 其他本地路径 → os.startfile（Win 自带，会用关联程序打开）
    - 全部失败 → 弹错
    """
    target = target.strip()
    try:
        if target.lower().startswith(("http://", "https://")):
            webbrowser.open(target)
            return
        if not os.path.exists(target):
            # .lnk 可能指向 UAC 保护目录，尝试解析
            if target.lower().endswith(".lnk") and sys.platform == "win32":
                import win32com.client  # type: ignore
                try:
                    shell = win32com.client.Dispatch("WScript.Shell")
                    real = shell.CreateShortCut(target).Targetpath
                    if real and os.path.exists(real):
                        os.startfile(real)  # type: ignore[attr-defined]
                        return
                except Exception:
                    pass
            messagebox.showerror("路径无效", f"找不到：\n{target}")
            return
        if sys.platform == "win32":
            os.startfile(target)  # type: ignore[attr-defined]
        else:
            subprocess.Popen([target], close_fds=True)
    except Exception as e:
        messagebox.showerror("启动失败", f"{title}\n\n{e}")


# ---------------------------------------------------------------------------
# 日记 Tab —— Markdown 文件读写
# ---------------------------------------------------------------------------
def build_diary_tab(self):
    """
    日记 Tab：
    - 左侧日期列表（最近 N 天）
    - 右侧：标题 + Markdown 编辑区（用 CTkTextbox）+ 保存
    - 文件存于 data/diary/YYYY-MM-DD.md
    """
    outer = ctk.CTkFrame(self.tab_diary, fg_color="transparent")
    outer.pack(fill="both", expand=True, padx=12, pady=12)

    # ---- 左侧 ----
    left = ctk.CTkFrame(outer, fg_color=th.PALETTE["bg_elevated"],
                        corner_radius=10, width=170)
    left.pack(side="left", fill="y", padx=(0, 8))
    left.pack_propagate(False)

    head = ctk.CTkFrame(left, fg_color="transparent")
    head.pack(fill="x", padx=10, pady=10)
    ctk.CTkLabel(
        head, text="日记", font=th.F_HEADING,
        text_color=th.PALETTE["text"],
    ).pack(side="left")
    ctk.CTkButton(
        head, text="＋ 今天", width=70, height=26,
        font=th.F_BODY,
        fg_color=th.PALETTE["accent"],
        hover_color="#ff8585",
        command=self._on_diary_new_today,
    ).pack(side="right")

    self.diary_list = ctk.CTkScrollableFrame(
        left, fg_color=th.PALETTE["bg_card"],
    )
    self.diary_list.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    # ---- 右侧 ----
    right = ctk.CTkFrame(outer, fg_color=th.PALETTE["bg_elevated"],
                         corner_radius=10)
    right.pack(side="left", fill="both", expand=True)

    head_r = ctk.CTkFrame(right, fg_color="transparent")
    head_r.pack(fill="x", padx=10, pady=8)

    self.lbl_diary_date = ctk.CTkLabel(
        head_r, text="（未选择）",
        font=th.font(15, "bold"), text_color=th.PALETTE["text"],
    )
    self.lbl_diary_date.pack(side="left")

    ctk.CTkButton(
        head_r, text="💾 保存", width=80, height=28,
        font=th.F_BUTTON,
        fg_color=th.PALETTE["success"],
        hover_color="#6ee7a0",
        text_color="#0a2a14",
        command=self._on_diary_save,
    ).pack(side="right", padx=(4, 0))
    ctk.CTkButton(
        head_r, text="📂 打开文件夹", width=100, height=28,
        font=th.F_BODY,
        fg_color=th.PALETTE["bg_card"],
        border_width=1, border_color=th.PALETTE["border"],
        text_color=th.PALETTE["text"],
        command=self._on_diary_open_folder,
    ).pack(side="right", padx=4)

    # 标题输入
    self.var_diary_title = ctk.StringVar()
    ctk.CTkEntry(
        right, textvariable=self.var_diary_title,
        placeholder_text="标题（可选）",
        height=30, font=th.F_BODY,
        fg_color=th.PALETTE["bg_card"],
        border_color=th.PALETTE["border"],
        text_color=th.PALETTE["text"],
    ).pack(fill="x", padx=10, pady=(0, 6))

    # Markdown 编辑区
    self.txt_diary = ctk.CTkTextbox(
        right,
        font=("Consolas", 12),
        fg_color=th.PALETTE["bg_card"],
        text_color=th.PALETTE["text"],
        border_width=1, border_color=th.PALETTE["border"],
        corner_radius=8,
        wrap="word",
    )
    self.txt_diary.pack(fill="both", expand=True, padx=10, pady=(0, 10))
    # 占位提示
    self.txt_diary.insert("0.0",
        "# 标题\n\n今天专注了 X 个番茄。主要完成了：\n\n- \n- \n\n明日计划：\n")
    # 先不绑定 - 一选日期再 enable；这里直接可编辑

    self._current_diary_date: Optional[str] = None
    self.refresh_diary_list()


def refresh_diary_list(self):
    for w in self.diary_list.winfo_children():
        w.destroy()

    rows = db.list_diaries(limit=120)
    if not rows:
        ctk.CTkLabel(
            self.diary_list, text="还没有日记。\n点“＋ 今天”开始。",
            font=th.F_SMALL, text_color=th.PALETTE["text_dim"],
            justify="center",
        ).pack(pady=20)
        return

    for r in rows:
        # 简略显示：日期 + 标题前 14 字
        sub = r.title or ""
        if len(sub) > 14:
            sub = sub[:14] + "…"
        b = ctk.CTkButton(
            self.diary_list,
            text=f"{r.date}\n{sub}" if sub else r.date,
            font=th.F_BODY, height=44, anchor="w",
            fg_color=th.PALETTE["bg_card"] if r.date != self._current_diary_date
                    else th.PALETTE["accent_dim"],
            hover_color=th.PALETTE["border"],
            text_color=th.PALETTE["text"],
            command=lambda d=r.date: self._on_diary_select(d),
        )
        b.pack(fill="x", padx=4, pady=2)


def _on_diary_select(self, date_str: str):
    # 若有未保存的当前日记，提示
    if self._current_diary_date and self._current_diary_date != date_str:
        # 不强制保存，简化：直接切换
        pass
    self._current_diary_date = date_str
    meta = db.get_diary(date_str)
    self.lbl_diary_date.configure(text=date_str)
    self.var_diary_title.set(meta.title if meta else "")
    body = db.read_diary_body(meta.file_path) if meta else ""
    self.txt_diary.delete("0.0", "end")
    if body:
        self.txt_diary.insert("0.0", body)
    self.refresh_diary_list()


def _on_diary_new_today(self):
    today = dt.date.today().strftime("%Y-%m-%d")
    if not db.get_diary(today):
        # 写入初始模板
        db.upsert_diary(today, title=None,
                        file_path=f"diary/{today}.md", body="")
    self._on_diary_select(today)


def _on_diary_save(self):
    if not self._current_diary_date:
        messagebox.showwarning("提示", "请先在左侧选择或新建一篇日记。")
        return
    title = self.var_diary_title.get().strip() or None
    body = self.txt_diary.get("0.0", "end-1c")
    db.upsert_diary(
        self._current_diary_date, title,
        file_path=f"diary/{self._current_diary_date}.md",
        body=body,
    )
    self.refresh_diary_list()
    # 给一个轻量反馈：状态栏短暂显示
    try:
        self.lbl_diary_date.configure(
            text=f"{self._current_diary_date}  ·  已保存 ✓",
            text_color=th.PALETTE["success"],
        )
        self.after(1500, lambda: self.lbl_diary_date.configure(
            text=self._current_diary_date, text_color=th.PALETTE["text"]))
    except Exception:
        pass


def _on_diary_open_folder(self):
    from ..core.paths import DATA_DIR
    folder = DATA_DIR / "diary"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform == "win32":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(folder)])
    except Exception as e:
        messagebox.showerror("打开失败", str(e))
