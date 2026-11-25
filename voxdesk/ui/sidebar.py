"""Left navigation: projects (chats + output folders) and free tasks."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (QHBoxLayout, QInputDialog, QLineEdit, QMenu, QMessageBox, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..store.project import Project, Workspace
from .icons import icon
from .theme import T

ROLE = Qt.UserRole + 1


class Sidebar(QWidget):
    chat_selected = Signal(str, str)       # project root, chat dir
    chat_removed = Signal(str)             # chat dir
    project_changed = Signal(str)          # project root (renamed / outputs changed)

    def __init__(self, workspace: Workspace, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.ws = workspace
        self._current_chat = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        self.search = QLineEdit(placeholderText="Filter chats…  (Ctrl+K)")
        self.search.addAction(icon("search"), QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setRootIsDecorated(False)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.itemClicked.connect(self._clicked)
        self.tree.itemDoubleClicked.connect(self._double)
        self.tree.setExpandsOnDoubleClick(False)
        lay.addWidget(self.tree, 1)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.new_project_btn = QPushButton(icon("folder"), " Project")
        self.new_project_btn.setToolTip("Create a new project")
        self.new_chat_btn = QPushButton(icon("plus", T["on_accent"]), " New chat")
        self.new_chat_btn.setProperty("role", "primary")
        self.new_chat_btn.setToolTip("New chat in the selected project, or a free task (Ctrl+N)")
        row.addWidget(self.new_project_btn)
        row.addWidget(self.new_chat_btn, 1)
        lay.addLayout(row)
        self.new_project_btn.clicked.connect(self.new_project)
        self.new_chat_btn.clicked.connect(self.new_chat)
        self.refresh()

    # ------------------------------------------------------------------ build
    def _header(self, text: str, kind: str) -> QTreeWidgetItem:
        it = QTreeWidgetItem([text])
        f = QFont()
        f.setPointSizeF(8)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 1)
        it.setFont(0, f)
        it.setForeground(0, Qt.gray)
        it.setFlags(Qt.ItemIsEnabled)
        it.setData(0, ROLE, {"kind": kind})
        return it

    def refresh(self) -> None:
        expanded = {self.tree.topLevelItem(i).child(j).data(0, ROLE).get("root")
                    for i in range(self.tree.topLevelItemCount())
                    for j in range(self.tree.topLevelItem(i).childCount())
                    if self.tree.topLevelItem(i).child(j).isExpanded()}
        first = self.tree.topLevelItemCount() == 0
        self.tree.clear()
        projects = self._header("PROJECTS", "projects")
        self.tree.addTopLevelItem(projects)
        for p in self.ws.projects():
            pit = QTreeWidgetItem([p.name])
            pit.setIcon(0, icon("folder", T["text2"]))
            pit.setData(0, ROLE, {"kind": "project", "root": str(p.root)})
            chats = p.chats()
            pit.setToolTip(0, f"{p.root}\n{len(chats)} chats")
            projects.addChild(pit)
            for c in chats:
                self._add_chat(pit, p, c.dir, c.title)
            out = QTreeWidgetItem(["Output folders"])
            out.setIcon(0, icon("folder-open"))
            out.setForeground(0, Qt.gray)
            out.setData(0, ROLE, {"kind": "outputs", "root": str(p.root)})
            pit.addChild(out)
            for name in p.output_names():
                o = QTreeWidgetItem([name])
                o.setForeground(0, Qt.gray)
                o.setData(0, ROLE, {"kind": "output", "root": str(p.root), "name": name})
                o.setToolTip(0, f"{p.output_path(name)}\nDouble-click to open")
                out.addChild(o)
            pit.setExpanded(first or str(p.root) in expanded)
        if not self.ws.projects():
            hint = QTreeWidgetItem(["No projects yet – click “Project”"])
            hint.setFlags(Qt.ItemIsEnabled)
            hint.setForeground(0, Qt.gray)
            projects.addChild(hint)

        free = self._header("FREE TASKS", "free")
        self.tree.addTopLevelItem(free)
        for c in self.ws.scratch.chats():
            self._add_chat(free, self.ws.scratch, c.dir, c.title)
        projects.setExpanded(True)
        free.setExpanded(True)
        self._filter(self.search.text())
        self.select_chat(self._current_chat)

    def _add_chat(self, parent: QTreeWidgetItem, p: Project, d: Path, title: str) -> None:
        it = QTreeWidgetItem([title])
        it.setIcon(0, icon("chat"))
        it.setData(0, ROLE, {"kind": "chat", "root": str(p.root), "dir": str(d)})
        parent.addChild(it)

    def _iter(self):
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            it = stack.pop()
            yield it
            stack.extend(it.child(i) for i in range(it.childCount()))

    def select_chat(self, chat_dir: str) -> None:
        self._current_chat = chat_dir
        for it in self._iter():
            d = it.data(0, ROLE) or {}
            if d.get("kind") == "chat" and d.get("dir") == chat_dir:
                self.tree.setCurrentItem(it)
                p = it.parent()
                while p:
                    p.setExpanded(True)
                    p = p.parent()
                return

    def _filter(self, text: str) -> None:
        t = text.strip().lower()
        for it in self._iter():
            d = it.data(0, ROLE) or {}
            if d.get("kind") == "chat":
                it.setHidden(bool(t) and t not in it.text(0).lower())
            elif d.get("kind") in ("outputs", "output"):
                it.setHidden(bool(t))
        if t:
            for it in self._iter():
                if (it.data(0, ROLE) or {}).get("kind") == "project":
                    it.setExpanded(True)

    # ------------------------------------------------------------------ helpers
    def _project(self, root: str) -> Project:
        return self.ws.scratch if Path(root) == self.ws.scratch.root else Project(Path(root))

    def selected_project(self) -> Project | None:
        it = self.tree.currentItem()
        while it is not None:
            d = it.data(0, ROLE) or {}
            if d.get("kind") == "free":
                return self.ws.scratch
            if "root" in d:
                return self._project(d["root"])
            it = it.parent()
        return None

    # ------------------------------------------------------------------ actions
    def _clicked(self, it: QTreeWidgetItem) -> None:
        d = it.data(0, ROLE) or {}
        if d.get("kind") == "chat":
            self._current_chat = d["dir"]
            self.chat_selected.emit(d["root"], d["dir"])
        elif d.get("kind") in ("project", "outputs"):
            it.setExpanded(not it.isExpanded())

    def _double(self, it: QTreeWidgetItem) -> None:
        d = it.data(0, ROLE) or {}
        if d.get("kind") == "output":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._project(d["root"]).output_path(d["name"]))))

    def new_project(self) -> None:
        name, ok = QInputDialog.getText(self, "New project", "Project name:")
        if ok and name.strip():
            p = self.ws.create_project(name.strip())
            log = p.create_chat("Chat 1")
            self._current_chat = str(log.dir)
            self.refresh()
            self.chat_selected.emit(str(p.root), str(log.dir))

    def new_chat(self, project: Project | None = None) -> None:
        p = project or self.selected_project() or self.ws.scratch
        default = "New free task" if p.is_scratch else f"Chat {len(p.chats()) + 1}"
        title, ok = QInputDialog.getText(self, "New chat", f"Title (in “{p.name}”):", text=default)
        if ok:
            log = p.create_chat(title.strip() or default)
            self._current_chat = str(log.dir)
            self.refresh()
            self.chat_selected.emit(str(p.root), str(log.dir))

    def _menu(self, pos) -> None:
        it = self.tree.itemAt(pos)
        if it is None:
            return
        d = it.data(0, ROLE) or {}
        kind = d.get("kind")
        m = QMenu(self)
        if kind == "project":
            p = self._project(d["root"])
            m.addAction(icon("plus"), "New chat", lambda: self.new_chat(p))
            m.addAction("Rename project…", lambda: self._rename_project(p))
            m.addAction(icon("folder-open"), "Open project folder",
                        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.root))))
            m.addAction("Edit pronunciation dictionary",
                        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.root / "pronunciation.tsv"))))
            m.addAction("Add output folder…", lambda: self._add_output(p))
        elif kind in ("outputs", "output"):
            p = self._project(d["root"])
            m.addAction("Add output folder…", lambda: self._add_output(p))
            if kind == "output":
                m.addAction(icon("folder-open"), "Open", lambda: self._double(it))
        elif kind == "free":
            m.addAction(icon("plus"), "New free task", lambda: self.new_chat(self.ws.scratch))
        elif kind == "chat":
            p = self._project(d["root"])
            m.addAction("Rename…", lambda: self._rename_chat(d))
            if p.is_scratch:
                mv = m.addMenu("Move to project")
                for other in self.ws.projects():
                    mv.addAction(other.name, lambda o=other: self._move(d, o))
                mv.setEnabled(bool(self.ws.projects()))
            m.addAction(icon("folder-open"), "Open chat folder",
                        lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(d["dir"])))
            m.addSeparator()
            m.addAction(icon("trash"), "Delete chat…", lambda: self._delete(d))
        if m.actions():
            m.exec(self.tree.viewport().mapToGlobal(pos))

    def _rename_project(self, p: Project) -> None:
        name, ok = QInputDialog.getText(self, "Rename project", "Name:", text=p.name)
        if ok and name.strip():
            p.rename(name.strip())
            self.refresh()
            self.project_changed.emit(str(p.root))

    def _add_output(self, p: Project) -> None:
        name, ok = QInputDialog.getText(self, "Add output folder",
                                        "Folder name (inside the project's output/) or an absolute path:")
        if ok and name.strip():
            p.add_output(name.strip())
            self.refresh()
            self.project_changed.emit(str(p.root))

    def _rename_chat(self, d: dict) -> None:
        from ..store.chatlog import ChatLog
        log = ChatLog(Path(d["dir"]))
        title, ok = QInputDialog.getText(self, "Rename chat", "Title:", text=ChatLog.read_meta(log.dir).get("title", ""))
        if ok and title.strip():
            log.rename(title.strip())
            self.refresh()
            if d["dir"] == self._current_chat:
                self.chat_selected.emit(d["root"], d["dir"])

    def _move(self, d: dict, other: Project) -> None:
        dest = self._project(d["root"]).move_chat_to(Path(d["dir"]), other)
        self.chat_removed.emit(d["dir"])
        self._current_chat = str(dest)
        self.refresh()
        self.chat_selected.emit(str(other.root), str(dest))

    def _delete(self, d: dict) -> None:
        r = QMessageBox.question(self, "Delete chat",
                                 "Move this chat to the project's .trash folder?\n"
                                 "Generated audio in output folders is kept.")
        if r == QMessageBox.Yes:
            self._project(d["root"]).delete_chat(Path(d["dir"]))
            self.chat_removed.emit(d["dir"])
            self.refresh()
