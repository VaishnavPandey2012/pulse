"""Double-click entry point for the portable Pulse application."""

import os
import re
import sys
import threading
import tkinter as tk
import webbrowser
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from tkinter import messagebox

from pulse import __version__, probe
from pulse.__main__ import instance
from pulse.server import WEB, OwnerServer
from pulse.service import Service
from pulse.store import Store
from pulse.views import snapshot
from pulse.worker import Worker


def approved(text):
    hosts = sorted({v.lower() for v in re.split(r"[\s,]+", text.strip()) if v})
    for host in hosts:
        probe.validate_url(f"https://{host}/", hosts)
    return hosts


def serve(stack, folder, demo, hosts):
    db = folder / ("demo.db" if demo else "pulse.db")
    stack.enter_context(instance(db))
    store = Store(db)
    stack.callback(store.close)
    service = Service(store, [] if demo else hosts)
    if demo and not snapshot(service)["demo"]:
        service.demo("advance")
    server = stack.enter_context(OwnerServer(service, 0))
    worker = Worker(service)
    worker.start()
    stack.callback(worker.close)
    thread = threading.Thread(target=server.serve_forever, args=(0.1,), daemon=True)
    thread.start()
    stack.callback(thread.join)
    stack.callback(server.shutdown)
    return server.url + "/"


def launch(root, folder, testing):
    root.title("Pulse")
    root.resizable(False, False)
    root.configure(bg="#080e18", padx=26, pady=22)
    if (WEB / "pulse.ico").exists():
        root.iconbitmap(str(WEB / "pulse.ico"))
    stack = ExitStack()
    url = ""
    current = None
    status = tk.StringVar(value="Starting Pulse…")
    config = folder / "hosts.txt"
    value = tk.StringVar(value=config.read_text("utf8") if config.is_file() else "")

    def label(text, size=10, color="#b3c6dc", bold=False, **opts):
        widget = tk.Label(
            root,
            text=text,
            bg="#080e18",
            fg=color,
            justify="left",
            font=("Segoe UI", size, "bold" if bold else "normal"),
            **opts,
        )
        widget.pack(anchor="w", pady=3)
        return widget

    def button(parent, text, action, primary=False):
        widget = tk.Button(
            parent,
            text=text,
            command=action,
            relief="flat",
            cursor="hand2",
            font=("Segoe UI", 11, "bold"),
            padx=14,
            pady=7,
            fg="#071728" if primary else "#e8f3ff",
            bg="#9bceff" if primary else "#19283a",
            activebackground="#cbe6ff",
            activeforeground="#071728",
        )
        widget.pack(side="left", padx=(0, 8))
        return widget

    def show():
        if url and not testing:
            webbrowser.open(url + "?theme=dark", new=2)

    def switch(demo):
        nonlocal url, current
        try:
            hosts = [] if demo else approved(value.get())
            if not demo and not hosts:
                raise ValueError("Enter a hostname you control, such as example.org.")
            if current != (demo, hosts):
                stack.close()
                current, url = None, ""
                if not demo:
                    config.write_text(", ".join(hosts), encoding="utf8")
                url = serve(stack, folder, demo, hosts)
                current = (demo, hosts)
            status.set(("Offline demo" if demo else "My sites") + "   •   " + url)
            show()
        except Exception as exc:
            if not url:
                stack.close()
                status.set("Stopped. Choose a workspace to restart.")
            if testing:
                raise
            messagebox.showerror("Pulse", str(exc), parent=root)

    label("Pulse", 26, "#f5f9ff", True)
    label("", 11, "#96ceff", textvariable=status)
    controls = tk.Frame(root, bg="#080e18")
    controls.pack(anchor="w", pady=(12, 20))
    button(controls, "Open dashboard", show, True)
    button(controls, "Offline demo", lambda: switch(True))
    label("Monitor your own sites", 13, "#f5f9ff", True)
    label(
        "Enter exact hostnames separated by commas.\nUse only sites you control, for example example.org."
    )
    field = tk.Entry(
        root,
        font=("Segoe UI", 12),
        width=39,
        relief="flat",
        bg="#162336",
        fg="#f5f9ff",
        insertbackground="white",
        textvariable=value,
    )
    field.pack(fill="x", ipady=7, pady=(8, 12))
    field.bind("<Return>", lambda e: switch(False))
    bottom = tk.Frame(root, bg="#080e18")
    bottom.pack(anchor="w", pady=(0, 15))
    button(bottom, "My sites", lambda: switch(False), True)
    button(bottom, "Stop and quit", root.destroy)
    label(
        "Keep this window open while monitoring.\nClosing it stops checks. Your history stays on this PC."
    )
    label("Windows x64   /   " + __version__, 9, "#8ba5c2")
    try:
        switch(True)
        if testing:
            # The packaged smoke test runs in a disposable directory, without live sites.
            assert approved("EXAMPLE.ORG, example.org") == ["example.org"]
            value.set("example.org")
            switch(False)
            assert current == (False, ["example.org"])
            switch(True)
            Path("pulse-test.url.txt").write_text(url, encoding="ascii")

            def finish():
                if Path("pulse-test.stop").exists():
                    root.destroy()
                else:
                    root.after(200, finish)

            root.withdraw()
            root.after(200, finish)
            root.after(120000, root.destroy)
        root.mainloop()
    finally:
        stack.close()


def main():
    testing = sys.argv[1:] == ["--smoke-test"]
    root = tk.Tk()
    with ExitStack() as stack:
        folder = (
            Path(stack.enter_context(TemporaryDirectory()))
            if testing
            else Path(os.environ["LOCALAPPDATA"]) / "Pulse"
        )
        try:
            stack.enter_context(instance(folder / "desktop"))
            launch(root, folder, testing)
        except Exception as exc:
            if testing:
                Path("pulse-test.error.txt").write_text(str(exc), encoding="utf8")
                raise SystemExit(1) from exc
            messagebox.showerror("Pulse could not start", str(exc), parent=root)


if __name__ == "__main__":
    main()
