"""
MSI App Player Debloater
Requires: Python 3.9+, `pip install customtkinter`
In MSI App Player: Settings > Advanced > enable "Android Debug Bridge (ADB)" and note the port.
"""
import customtkinter as ctk
import subprocess, shutil, glob, os, json, threading, sys
from tkinter import messagebox

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

BG, PANEL, CARD, ACCENT, RED, MUTED = "#0f1117", "#161a23", "#1d2230", "#ff3b3b", "#e5484d", "#8b93a7"
BACKUP = os.path.join(os.path.expanduser("~"), ".msi_debloater_backup.json")

# Never touch these (prefix match)
PROTECTED = ("com.android.systemui", "com.android.providers", "com.google.android.gms",
             "com.google.android.gsf", "com.android.inputmethod", "android", "com.android.shell",
             "com.android.settings", "com.android.packageinstaller", "com.android.permissioncontroller",
             "com.bluestacks.settings", "com.uncube.launcher3")
# Heuristic "usually safe to remove" candidates (review before applying!)
SUGGESTED = ("com.android.chrome", "com.android.browser", "com.android.email", "com.android.calendar",
             "com.android.music", "com.android.gallery3d", "com.android.calculator2", "com.android.deskclock",
             "com.android.dialer", "com.android.contacts", "com.android.stk", "com.android.printspooler",
             "com.android.bips", "com.android.wallpaper", "com.android.egg", "com.android.musicfx",
             "com.android.soundrecorder", "com.android.camera", "com.android.quicksearchbox",
             "com.google.android.youtube", "com.google.android.apps.", "com.google.android.videos",
             "com.google.android.music", "com.google.android.talk", "com.bluestacks.help",
             "com.bluestacks.appmart", "com.bluestacks.gamepophelper")


def find_adb():
    p = shutil.which("adb")
    if p:
        return p
    for pat in (r"C:\Program Files\BlueStacks_msi*\HD-Adb.exe", r"C:\Program Files (x86)\BlueStacks_msi*\HD-Adb.exe",
                r"C:\Program Files\*MSI*App*Player*\HD-Adb.exe", r"C:\Program Files\BlueStacks*\HD-Adb.exe"):
        hits = glob.glob(pat)
        if hits:
            return hits[0]
    return None


def tag(pkg):
    if pkg.startswith(PROTECTED):
        return "protected"
    return "suggested" if pkg.startswith(SUGGESTED) else "normal"


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("MSI App Player Debloater")
        self.geometry("1040x700")
        self.minsize(900, 600)
        self.configure(fg_color=BG)
        self.adb, self.serial = find_adb(), None
        self.pkgs, self.selected = [], set()

        # ---- Sidebar ----
        sb = ctk.CTkFrame(self, width=250, fg_color=PANEL, corner_radius=0)
        sb.pack(side="left", fill="y")
        sb.pack_propagate(False)
        ctk.CTkLabel(sb, text="⚡ DEBLOATER", font=("Segoe UI", 22, "bold"), text_color=ACCENT).pack(anchor="w", padx=22, pady=(26, 0))
        ctk.CTkLabel(sb, text="for MSI App Player", font=("Segoe UI", 12), text_color=MUTED).pack(anchor="w", padx=22, pady=(0, 22))

        self.status = ctk.CTkLabel(sb, text="● Disconnected", font=("Segoe UI", 13, "bold"), text_color=RED)
        self.status.pack(anchor="w", padx=22)
        ctk.CTkLabel(sb, text=self.adb or "ADB not found – install platform-tools", font=("Segoe UI", 10),
                     text_color=MUTED, wraplength=200, justify="left").pack(anchor="w", padx=22, pady=(2, 16))

        ctk.CTkLabel(sb, text="ADB PORT", font=("Segoe UI", 10, "bold"), text_color=MUTED).pack(anchor="w", padx=22)
        self.port = ctk.CTkEntry(sb, fg_color=CARD, border_width=0, height=36)
        self.port.insert(0, "5555")
        self.port.pack(fill="x", padx=22, pady=(4, 10))
        self.btn(sb, "Connect", self.connect, ACCENT).pack(fill="x", padx=22, pady=4)
        self.btn(sb, "Refresh packages", self.load, CARD).pack(fill="x", padx=22, pady=4)

        ctk.CTkLabel(sb, text="SHOW", font=("Segoe UI", 10, "bold"), text_color=MUTED).pack(anchor="w", padx=22, pady=(22, 4))
        self.scope = ctk.CTkSegmentedButton(sb, values=["User", "System", "All"], command=lambda _: self.load(),
                                            fg_color=CARD, selected_color=ACCENT, unselected_color=CARD)
        self.scope.set("System")
        self.scope.pack(fill="x", padx=22)
        self.stats = ctk.CTkLabel(sb, text="", font=("Segoe UI", 12), text_color=MUTED, justify="left")
        self.stats.pack(side="bottom", anchor="w", padx=22, pady=22)

        # ---- Main ----
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.pack(side="left", fill="both", expand=True, padx=22, pady=22)
        self.search = ctk.CTkEntry(main, placeholder_text="🔍  Search packages…", height=42, fg_color=PANEL, border_width=0)
        self.search.pack(fill="x")
        self.search.bind("<KeyRelease>", lambda e: self.render())

        self.listbox = ctk.CTkScrollableFrame(main, fg_color=PANEL, corner_radius=12)
        self.listbox.pack(fill="both", expand=True, pady=12)

        bar = ctk.CTkFrame(main, fg_color="transparent")
        bar.pack(fill="x")
        self.btn(bar, "Select suggested", self.select_suggested, CARD).pack(side="left", padx=(0, 6))
        self.btn(bar, "Clear", self.clear, CARD).pack(side="left", padx=6)
        self.btn(bar, "Restore…", self.restore, CARD).pack(side="left", padx=6)
        self.btn(bar, "Uninstall", lambda: self.apply("uninstall"), RED).pack(side="right", padx=(6, 0))
        self.btn(bar, "Disable (safer)", lambda: self.apply("disable"), ACCENT).pack(side="right", padx=6)

        self.log = ctk.CTkTextbox(main, height=90, fg_color=PANEL, font=("Consolas", 11), text_color=MUTED)
        self.log.pack(fill="x", pady=(12, 0))
        self.write("Ready. Enable ADB in MSI App Player settings, then press Connect.")

    # ---- helpers ----
    def btn(self, parent, text, cmd, color):
        return ctk.CTkButton(parent, text=text, command=cmd, fg_color=color, hover_color="#2a3145" if color == CARD else None,
                             height=38, corner_radius=10, font=("Segoe UI", 13, "bold"))

    def write(self, msg):
        self.log.insert("end", msg + "\n")
        self.log.see("end")

    def run(self, *args, timeout=30):
        if not self.adb:
            return "ADB not found"
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        r = subprocess.run([self.adb, *args], capture_output=True, text=True, timeout=timeout, creationflags=flags)
        return (r.stdout + r.stderr).strip()

    def bg(self, fn):
        threading.Thread(target=fn, daemon=True).start()

    # ---- actions ----
    def connect(self):
        def job():
            self.serial = f"127.0.0.1:{self.port.get().strip()}"
            self.after(0, self.write, self.run("connect", self.serial))
            ok = self.serial in self.run("devices") and "device" in self.run("devices").split(self.serial)[-1][:12]
            self.after(0, lambda: self.status.configure(text="● Connected" if ok else "● Disconnected",
                                                        text_color="#3ddc84" if ok else RED))
            if ok:
                self.after(0, self.load)
        self.bg(job)

    def load(self):
        if not self.serial:
            return self.write("Connect first.")
        flag = {"User": ["-3"], "System": ["-s"], "All": []}[self.scope.get()]

        def job():
            out = self.run("-s", self.serial, "shell", "pm", "list", "packages", *flag)
            self.pkgs = sorted(l.split(":", 1)[1].strip() for l in out.splitlines() if l.startswith("package:"))
            self.after(0, self.render)
            self.after(0, self.write, f"Loaded {len(self.pkgs)} packages.")
        self.bg(job)

    def render(self):
        for w in self.listbox.winfo_children():
            w.destroy()
        q = self.search.get().lower()
        shown = [p for p in self.pkgs if q in p.lower()][:400]
        colors = {"protected": ("🔒 PROTECTED", MUTED), "suggested": ("● SUGGESTED", "#ffb020"), "normal": ("", MUTED)}
        for p in shown:
            t = tag(p)
            row = ctk.CTkFrame(self.listbox, fg_color=CARD, corner_radius=8)
            row.pack(fill="x", pady=2, padx=2)
            cb = ctk.CTkCheckBox(row, text=p, font=("Segoe UI", 12), border_color=ACCENT, fg_color=ACCENT,
                                 command=lambda p=p: self.toggle(p))
            cb.pack(side="left", padx=12, pady=8)
            if p in self.selected:
                cb.select()
            if t == "protected":
                cb.configure(state="disabled")
            ctk.CTkLabel(row, text=colors[t][0], font=("Segoe UI", 10, "bold"), text_color=colors[t][1]).pack(side="right", padx=12)
        self.stats.configure(text=f"{len(self.pkgs)} packages\n{len(self.selected)} selected")

    def toggle(self, p):
        self.selected ^= {p}
        self.stats.configure(text=f"{len(self.pkgs)} packages\n{len(self.selected)} selected")

    def select_suggested(self):
        self.selected |= {p for p in self.pkgs if tag(p) == "suggested"}
        self.render()

    def clear(self):
        self.selected.clear()
        self.render()

    def apply(self, mode):
        targets = [p for p in self.selected if tag(p) != "protected"]
        if not targets:
            return self.write("Nothing selected.")
        if not messagebox.askyesno("Confirm", f"{mode.title()} {len(targets)} package(s)?\nA restore list will be saved."):
            return

        def job():
            done = []
            for p in targets:
                cmd = ["pm", "disable-user", "--user", "0", p] if mode == "disable" else ["pm", "uninstall", "-k", "--user", "0", p]
                res = self.run("-s", self.serial, "shell", *cmd)
                self.after(0, self.write, f"{mode} {p}: {res}")
                if "Success" in res or "new state" in res:
                    done.append(p)
            try:
                old = json.load(open(BACKUP)) if os.path.exists(BACKUP) else []
                json.dump(sorted(set(old) | set(done)), open(BACKUP, "w"), indent=1)
            except Exception as e:
                self.after(0, self.write, f"Backup failed: {e}")
            self.selected -= set(done)
            self.after(0, self.load)
        self.bg(job)

    def restore(self):
        if not os.path.exists(BACKUP):
            return self.write("No backup list found.")
        pkgs = json.load(open(BACKUP))
        if not messagebox.askyesno("Restore", f"Re-enable/reinstall {len(pkgs)} packages?"):
            return

        def job():
            for p in pkgs:
                self.run("-s", self.serial, "shell", "pm", "enable", p)
                res = self.run("-s", self.serial, "shell", "cmd", "package", "install-existing", p)
                self.after(0, self.write, f"restore {p}: {res}")
            os.remove(BACKUP)
            self.after(0, self.load)
        self.bg(job)


if __name__ == "__main__":
    App().mainloop()
