#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
mybind.py

Bilingual (FR/EN) minimal GUI, in one window, to:
1) Choose a JSON SOURCE file (binds to copy).
2) Choose one OR multiple JSON TARGET files (where to apply).
3) Save results next to each TARGET with a suffix, or let the user pick one output file
   (single target) / one output folder (multiple targets).
4) Remove all existing "key" fields in the target(s).
5) Copy "key" fields from the source for common modules.
6) Save and report what was done, file by file (binds applied, modules left without a bind).

Notes:
- The initial folder for the dialogs opens in the Minecraft config folder under %APPDATA%:
  %APPDATA%\.minecraft\config\Myau
  If that exact folder is missing, we fall back to %APPDATA%\.minecraft\config, else the user home.
- The last SOURCE that worked is filled in at the next start.
- Files given on the command line (or dropped on the script in Windows) are the TARGETS:
  python mybind.py config1.json config2.json
- Language (FR/EN) is auto-detected from the OS locale.
- You can force behavior with the constants just below.
- The SOURCE and TARGET files are not modified (unless you pick one yourself as the output
  file with ASK_WHERE_TO_SAVE). If the output file already exists with other content,
  the old one is kept as <name>.bak.
"""

import json
import os
import locale
import shutil
import sys
import tkinter as tk
from collections import namedtuple
from tkinter import filedialog, ttk

# -------------------------
# User-tunable constants
# -------------------------
# If True, we ask the user where to save the output file(s).
# - Single target: we ask for a specific output file (Save As).
# - Multiple targets: we ask for ONE output folder; filenames will be auto-generated there.
# If False, we save automatically next to each TARGET, with the suffix/pattern.
ASK_WHERE_TO_SAVE = False

# Pattern used when ASK_WHERE_TO_SAVE == False, OR when multiple targets and user picked an output folder.
# {base} is the TARGET filename without extension.
# >>> Requested suffix: "_mybind"
OUTPUT_NAME_PATTERN = "{base}_mybind.json"

# Default directory where file dialogs will open.
# By default: %APPDATA%\.minecraft\config\Myau (Windows)
def _compute_default_dir():
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidate = os.path.join(appdata, r".minecraft\config\Myau")
        if os.path.isdir(candidate):
            return candidate
        # fallback: config folder
        fallback = os.path.join(appdata, r".minecraft\config")
        if os.path.isdir(fallback):
            return fallback
    # last resort: user home
    return os.path.expanduser("~")

DEFAULT_DIR = _compute_default_dir()


# -------------------------
# i18n (very small helper)
# -------------------------
def detect_lang():
    """Return 'fr' if system locale looks French, else 'en'."""
    try:
        # locale.getdefaultlocale() can raise in some environments; guard defensively
        lang = (locale.getlocale()[0] or locale.getdefaultlocale()[0] or "").lower()
    except Exception:
        lang = ""
    return "fr" if lang.startswith("fr") else "en"


LANG = detect_lang()

TXT = {
    "fr": {
        "title": "Appliquer des binds",
        "src_label": "Fichier SOURCE (avec les binds)",
        "dst_label": "Fichiers CIBLES (où appliquer)",
        "browse": "Parcourir…",
        "add": "Ajouter…",
        "remove": "Retirer",
        "apply": "Appliquer les binds",
        "close": "Fermer",
        "hint": "Choisissez la SOURCE, puis une ou plusieurs CIBLES. Les fichiers d'origine ne sont pas modifiés.",
        "json_src_title": "Fichier JSON SOURCE",
        "json_dsts_title": "Fichiers JSON CIBLES",
        "json_out_title": "Fichier de sortie (annuler : à côté du fichier CIBLE)",
        "dir_out_title": "Dossier de sortie (annuler : à côté de chaque fichier CIBLE)",
        "done": "Terminé. Fichiers générés : {count}",
        "failed": "Fichiers en échec : {count}",
        "applied": "Binds appliqués : {count}",
        "not_in_target": "Modules absents de cette config : {names}",
        "unbound": "Modules sans bind (absents de la SOURCE) : {names}",
        "err_load": "Impossible de charger '{path}' :\n{err}",
        "err_save": "Impossible de sauvegarder '{path}' :\n{err}",
        "err_not_config": "Ce fichier n'est pas une config Myau (liste de modules attendue).",
        "err_no_bind": "Le fichier SOURCE ne contient aucun bind :\n{path}",
        "err_no_common": "Aucun module en commun avec la SOURCE.",
    },
    "en": {
        "title": "Apply binds",
        "src_label": "SOURCE file (with the binds)",
        "dst_label": "TARGET files (to apply to)",
        "browse": "Browse…",
        "add": "Add…",
        "remove": "Remove",
        "apply": "Apply binds",
        "close": "Close",
        "hint": "Choose the SOURCE, then one or more TARGETS. The original files are not modified.",
        "json_src_title": "JSON SOURCE file",
        "json_dsts_title": "JSON TARGET files",
        "json_out_title": "Output file (cancel: next to the TARGET)",
        "dir_out_title": "Output folder (cancel: next to each TARGET)",
        "done": "Done. Generated files: {count}",
        "failed": "Failed files: {count}",
        "applied": "Binds applied: {count}",
        "not_in_target": "Modules missing from this config: {names}",
        "unbound": "Modules without a bind (missing from the SOURCE): {names}",
        "err_load": "Cannot load '{path}':\n{err}",
        "err_save": "Cannot save '{path}':\n{err}",
        "err_not_config": "This file is not a Myau config (list of modules expected).",
        "err_no_bind": "The SOURCE file has no bind:\n{path}",
        "err_no_common": "No module in common with the SOURCE.",
    },
}


def t(key, **kwargs):
    text = TXT.get(LANG, TXT["en"]).get(key, key)
    return text.format(**kwargs) if kwargs else text


# -------------------------
# Core JSON helpers
# -------------------------
def load_json(path):
    """Load a Myau config. Raise OSError or ValueError if it cannot be used."""
    # utf-8-sig: also accepts the BOM that some Windows editors add at the start of the file.
    with open(path, "r", encoding="utf-8-sig") as f:
        cfg = json.load(f)
    if not isinstance(cfg, dict):
        raise ValueError(t("err_not_config"))
    return cfg


def save_json(obj, path):
    """
    Save the Python object as JSON to the given file, in one go: if anything fails,
    a file already there is left as it was. An older file with other content is kept as .bak.
    """
    data = json.dumps(obj, indent=2, ensure_ascii=False).encode("utf-8")
    if os.path.exists(path):
        with open(path, "rb") as f:
            if f.read() == data:
                return
        shutil.copy2(path, path + ".bak")

    tmp_path = path + ".tmp"
    try:
        with open(tmp_path, "wb") as f:
            f.write(data)
        os.replace(tmp_path, path)
    except OSError:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def path_key(path):
    """Comparable form of a path (case and separators do not matter on Windows)."""
    return os.path.normcase(os.path.abspath(path))


def output_path(dst_path, out_dir, taken):
    """
    Output path for a target, following OUTPUT_NAME_PATTERN. Never one of the `taken` paths
    (source, targets, files already generated): a number is added instead.
    """
    base = os.path.splitext(os.path.basename(dst_path))[0]
    root, ext = os.path.splitext(os.path.join(out_dir, OUTPUT_NAME_PATTERN.format(base=base)))
    path, number = root + ext, 2
    while path_key(path) in taken:
        path, number = f"{root}_{number}{ext}", number + 1
    return path


def bound_modules(cfg):
    """Names of the modules that have a real bind (key 0 means "no key" in Minecraft)."""
    return [m for m, params in cfg.items() if isinstance(params, dict) and params.get("key")]


def has_binds(cfg):
    """True if at least one module of the config has a 'key' field."""
    return any(isinstance(params, dict) and "key" in params for params in cfg.values())


def apply_binds(src_cfg, dst_cfg):
    """
    Remove all 'key' fields from dst_cfg, then copy 'key' fields from src_cfg
    for modules present in both.
    """
    # 1) remove
    for params in dst_cfg.values():
        if isinstance(params, dict):
            params.pop("key", None)

    # 2) copy
    for module, src_params in src_cfg.items():
        if not (isinstance(src_params, dict) and "key" in src_params):
            continue
        # A value that is not a module (number, text...) is left untouched.
        if isinstance(dst_cfg.get(module), dict):
            dst_cfg[module]["key"] = src_params["key"]

    return dst_cfg


# One generated file: its path, how many binds it received, the bound modules of the source
# that it does not have, and its own modules that lost their bind.
Result = namedtuple("Result", "path applied not_in_target unbound")


def apply_to_files(src_path, dst_paths, out_file=None, out_dir=None):
    """
    Apply the binds of the source file to each target file and save the results.
    Without out_file / out_dir, each result is saved next to its target.
    Return (list of Result, error messages): a target that fails does not stop the others.
    """
    try:
        src_cfg = load_json(src_path)
    except (OSError, ValueError) as e:
        return [], [t("err_load", path=src_path, err=e)]
    if not has_binds(src_cfg):
        # Going on would only erase every bind of the targets.
        return [], [t("err_no_bind", path=src_path)]

    src_binds = bound_modules(src_cfg)
    results = []
    errors = []
    taken = {path_key(p) for p in [src_path, *dst_paths]}

    for dst_path in dst_paths:
        try:
            dst_cfg = load_json(dst_path)
            if not any(isinstance(dst_cfg.get(m), dict) for m in src_cfg):
                raise ValueError(t("err_no_common"))
        except (OSError, ValueError) as e:
            errors.append(t("err_load", path=dst_path, err=e))
            continue

        before = bound_modules(dst_cfg)
        updated = apply_binds(src_cfg, dst_cfg)
        after = bound_modules(updated)
        out_path = out_file or output_path(dst_path, out_dir or os.path.dirname(dst_path), taken)
        try:
            save_json(updated, out_path)
        except (OSError, ValueError) as e:
            errors.append(t("err_save", path=out_path, err=e))
            continue
        taken.add(path_key(out_path))
        results.append(Result(
            out_path,
            len(after),
            [m for m in src_binds if m not in after],
            [m for m in before if "key" not in updated[m]],
        ))

    return results, errors


# -------------------------
# Last source used
# -------------------------
def settings_path():
    """%APPDATA%\\mybind\\settings.json on Windows, ~/.config/mybind/settings.json elsewhere."""
    folder = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(folder, "mybind", "settings.json")


def load_last_source():
    """Path of the last source used, or "" if there is none or if it no longer exists."""
    try:
        path = load_json(settings_path()).get("source")
    except (OSError, ValueError):
        return ""
    return path if isinstance(path, str) and os.path.isfile(path) else ""


def save_last_source(path):
    """Remember the source for the next start. Only a convenience: a failure is ignored."""
    try:
        os.makedirs(os.path.dirname(settings_path()), exist_ok=True)
        with open(settings_path(), "w", encoding="utf-8") as f:
            json.dump({"source": os.path.abspath(path)}, f, ensure_ascii=False)
    except (OSError, ValueError):
        pass


# -------------------------
# GUI
# -------------------------
FILETYPES = [("JSON files", "*.json"), ("All files", "*.*")]
PAD = 8


class App:
    """The window: source, targets, and what was done."""

    def __init__(self, root, src_path="", dst_paths=()):
        self.root = root
        self.src_path = ""
        self.dst_paths = []

        root.title(t("title"))
        frame = ttk.Frame(root, padding=PAD * 2)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)

        # Source
        ttk.Label(frame, text=t("src_label")).grid(row=0, column=0, sticky="w")
        self.src_entry = ttk.Entry(frame, width=70, state="readonly")
        self.src_entry.grid(row=1, column=0, sticky="ew")
        self.src_button = ttk.Button(frame, text=t("browse"), command=self.choose_source)
        self.src_button.grid(row=1, column=1, sticky="ew", padx=(PAD, 0))

        # Targets
        ttk.Label(frame, text=t("dst_label")).grid(row=2, column=0, sticky="w", pady=(PAD * 2, 0))
        self.dst_list = self._scrolled(
            frame, tk.Listbox, row=3, height=6, selectmode="extended", activestyle="none"
        )
        buttons = ttk.Frame(frame)
        buttons.grid(row=3, column=1, sticky="n", padx=(PAD, 0))
        self.add_button = ttk.Button(buttons, text=t("add"), command=self.choose_targets)
        self.add_button.pack(fill="x")
        self.remove_button = ttk.Button(buttons, text=t("remove"), command=self.remove_selected)
        self.remove_button.pack(fill="x", pady=(PAD // 2, 0))

        # Result
        self.output = self._scrolled(
            frame, tk.Text, row=4, height=10, width=70, wrap="word",
            font="TkDefaultFont", state="disabled", pady=(PAD * 2, 0),
        )
        self.output.tag_configure("ok", foreground="#1a7f37")
        self.output.tag_configure("error", foreground="#b3261e")
        frame.rowconfigure(3, weight=1)
        frame.rowconfigure(4, weight=2)

        # Actions
        actions = ttk.Frame(frame)
        actions.grid(row=5, column=0, columnspan=2, sticky="e", pady=(PAD * 2, 0))
        ttk.Button(actions, text=t("close"), command=root.destroy).pack(side="left")
        self.apply_button = ttk.Button(actions, text=t("apply"), command=self.apply)
        self.apply_button.pack(side="left", padx=(PAD, 0))

        root.bind("<Return>", self._on_return)
        root.bind("<Escape>", lambda _event: root.destroy())
        self.dst_list.bind("<Delete>", lambda _event: self.remove_selected())
        self.dst_list.bind("<<ListboxSelect>>", lambda _event: self.refresh_buttons())

        self.show([(t("hint"), None)])
        self.set_source(src_path)
        self.add_targets(dst_paths)
        (self.add_button if src_path else self.src_button).focus_set()
        if src_path and dst_paths:
            self.apply_button.focus_set()

    @staticmethod
    def _scrolled(parent, widget_class, row, pady=0, **options):
        """Create a list or a text with its vertical scrollbar."""
        box = ttk.Frame(parent)
        box.grid(row=row, column=0, sticky="nsew", pady=pady)
        widget = widget_class(box, **options)
        bar = ttk.Scrollbar(box, command=widget.yview)
        widget.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        widget.pack(side="left", fill="both", expand=True)
        return widget

    # --- choices ---
    def choose_source(self):
        path = filedialog.askopenfilename(
            parent=self.root, title=t("json_src_title"), initialdir=DEFAULT_DIR, filetypes=FILETYPES
        )
        if path:
            self.set_source(path)

    def choose_targets(self):
        # We use askopenfilenames to allow selecting one or multiple files.
        self.add_targets(filedialog.askopenfilenames(
            parent=self.root, title=t("json_dsts_title"), initialdir=DEFAULT_DIR, filetypes=FILETYPES
        ))

    def set_source(self, path):
        self.src_path = path
        self.src_entry.configure(state="normal")
        self.src_entry.delete(0, "end")
        self.src_entry.insert(0, path)
        self.src_entry.configure(state="readonly")
        self.src_entry.xview_moveto(1)  # the end of the path is the useful part
        self.refresh_buttons()

    def add_targets(self, paths):
        known = {path_key(p) for p in self.dst_paths}
        for path in paths:
            if path_key(path) not in known:
                known.add(path_key(path))
                self.dst_paths.append(path)
                folder, name = os.path.split(path)
                self.dst_list.insert("end", f"{name}   ({folder})")
        self.refresh_buttons()

    def remove_selected(self):
        for index in reversed(self.dst_list.curselection()):
            self.dst_list.delete(index)
            del self.dst_paths[index]
        self.refresh_buttons()

    def refresh_buttons(self):
        """Only offer what can be done now."""
        ready = bool(self.src_path and self.dst_paths)
        self.apply_button.state(["!disabled" if ready else "disabled"])
        selected = bool(self.dst_list.curselection())
        self.remove_button.state(["!disabled" if selected else "disabled"])

    def _on_return(self, _event):
        """Enter presses the focused button, else applies the binds."""
        focused = self.root.focus_get()
        (focused if isinstance(focused, ttk.Button) else self.apply_button).invoke()

    # --- processing ---
    def ask_output(self):
        """
        Where to save, as (file, folder):
        - If ASK_WHERE_TO_SAVE is False: always next to each target, using OUTPUT_NAME_PATTERN.
        - If True with a single target: ask for a single output file.
        - If True with several targets: ask for an output FOLDER to put all generated files.
        If the user cancels, we fall back to "next to each target".
        """
        if not ASK_WHERE_TO_SAVE:
            return None, None
        folder = os.path.dirname(self.dst_paths[0])
        if len(self.dst_paths) == 1:
            return filedialog.asksaveasfilename(
                parent=self.root,
                title=t("json_out_title"),
                defaultextension=".json",
                initialdir=folder,
                initialfile=os.path.basename(output_path(self.dst_paths[0], "", set())),
                filetypes=FILETYPES,
            ), None
        return None, filedialog.askdirectory(
            parent=self.root, title=t("dir_out_title"), initialdir=folder, mustexist=True
        )

    def apply(self):
        results, errors = apply_to_files(self.src_path, self.dst_paths, *self.ask_output())
        if results:
            save_last_source(self.src_path)
        lines = []
        if errors:
            lines.append((t("failed", count=len(errors)), "error"))
            lines += [(error, None) for error in errors]
        if results:
            lines.append((t("done", count=len(results)), "ok"))
        for result in results:
            lines.append((result.path, None))
            lines.append(("    " + t("applied", count=result.applied), None))
            if result.not_in_target:
                lines.append(("    " + t("not_in_target", names=", ".join(result.not_in_target)), None))
            if result.unbound:
                lines.append(("    " + t("unbound", names=", ".join(result.unbound)), None))
        self.show(lines)

    def show(self, lines):
        """Replace the result area with (text, tag) lines."""
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        for text, tag in lines:
            self.output.insert("end", text + "\n", tag or ())
        self.output.configure(state="disabled")


def main():
    root = tk.Tk()
    App(root, load_last_source(), [os.path.abspath(path) for path in sys.argv[1:]])
    root.update_idletasks()
    root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())
    root.mainloop()


if __name__ == "__main__":
    main()
