"""Double-click local Pulse 2 desktop launcher, isolated from Pulse Connect."""

import multiprocessing as mp
import os
import sys
import threading
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
BG, PANEL, TEXT, MUTED, ACCENT = "#091925", "#142e3b", "#f3f8fc", "#b6c8d2", "#94edd3"


def configure(home):
    # The Windows edition cannot inherit an externally bound or SMTP-enabled server profile.
    for key in tuple(os.environ):
        if key.startswith("PULSE_V2_") and key not in {"PULSE_V2_BUDGET", "PULSE_V2_PROVIDER"}:
            os.environ.pop(key)
    os.environ.update(DJANGO_SETTINGS_MODULE="monitor.settings", PULSE_V2_HOME=str(home))
    source = next((BASE / "source").glob("Pulse-*-source.zip"), None)
    if source:
        os.environ["PULSE_V2_SOURCE"] = str(source)
    import django

    django.setup()


@contextmanager
def exclusive(home):
    import msvcrt

    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (home / "desktop.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("Pulse 2.0 is already running. Use its open window.") from exc
        yield


def scheduler(home, stop, ready):
    configure(home)
    from django.contrib.sessions.models import Session
    from django.db import close_old_connections
    from django.utils.timezone import now

    from monitor.models import Throttle
    from monitor.worker import tick

    parent = mp.parent_process()
    cleanup = 0
    while parent and parent.is_alive() and not stop.is_set():
        if time.monotonic() >= cleanup:
            Session.objects.filter(expire_date__lt=now()).delete()
            Throttle.objects.filter(until__lt=now()).delete()
            cleanup = time.monotonic() + 3600
        count = tick()
        close_old_connections()
        ready.set()
        stop.wait(0.25 if count else 2)


def stop_child(process, stop):
    stop.set()
    process.join(3)
    if process.is_alive():
        process.terminate()
        process.join(5)
    process.close()


def services(stack, home):
    configure(home)
    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application
    from django.db import connections
    from waitress import create_server, wasyncore

    from monitor.__main__ import check_existing

    check_existing(home / "v2.sqlite3")
    call_command("migrate", verbosity=0, interactive=False)
    connections.close_all()
    stop, ready = mp.Event(), mp.Event()
    process = mp.Process(target=scheduler, args=(home, stop, ready), daemon=True)
    process.start()
    stack.callback(stop_child, process, stop)
    channels = {}
    server = create_server(
        get_wsgi_application(),
        host="127.0.0.1",
        port=0,
        map=channels,
        threads=4,
        connection_limit=48,
        asyncore_loop_timeout=0.2,
        max_request_body_size=2100000,
        max_request_header_size=16384,
        channel_timeout=30,
    )
    if server.effective_host != "127.0.0.1":
        raise RuntimeError("Loopback required.")
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    stack.callback(thread.join, 3)
    stack.callback(wasyncore.close_all, channels, True)
    stack.callback(server.task_dispatcher.shutdown)
    deadline = time.monotonic() + 45
    while not ready.wait(0.1):
        if time.monotonic() >= deadline or not process.is_alive():
            raise RuntimeError("The background checker could not start.")
    return f"http://127.0.0.1:{server.effective_port}/", process, thread


def controller(root, testing, home):
    import tkinter as tk
    import webbrowser

    root.title("Pulse 2.0")
    root.resizable(False, False)
    root.configure(bg=BG, padx=26, pady=24)
    icon = BASE / "pulse.ico"
    if icon.is_file():
        root.iconbitmap(str(icon))
    title = tk.Frame(root, bg=BG)
    title.pack(fill="x")
    symbol = tk.Canvas(title, width=40, height=40, bg=BG, highlightthickness=0)
    symbol.pack(side="left", padx=(0, 10))
    symbol.create_line(1, 22, 9, 22, 15, 7, 23, 33, 29, 17, 32, 22, 39, 22, fill=ACCENT, width=3)
    tk.Label(title, text="Pulse 2.0", font=("Segoe UI", 20, "bold"), fg=TEXT, bg=BG).pack(side="left")
    tk.Label(
        title, text="LOCAL", font=("Segoe UI", 9, "bold"), fg=ACCENT, bg=PANEL, padx=10, pady=4
    ).pack(side="right")
    status = tk.StringVar(value="Starting your workspace…")
    address = tk.StringVar(value="Preparing the local database")
    panel = tk.Frame(root, bg=PANEL, padx=16, pady=12)
    panel.pack(fill="x", pady=(20, 16))
    tk.Label(panel, textvariable=status, bg=PANEL, fg=TEXT, font=("Segoe UI", 12, "bold")).pack(
        anchor="w"
    )
    tk.Label(panel, textvariable=address, bg=PANEL, fg=ACCENT, font=("Consolas", 10)).pack(
        anchor="w", pady=(3, 0)
    )
    tk.Label(
        root,
        text="Keep Pulse open while checking your sites.\nClosing this window stops checks and keeps your\nhistory on this PC.",
        font=("Segoe UI", 10),
        fg=MUTED,
        bg=BG,
        justify="left",
    ).pack(anchor="w")
    controls = tk.Frame(root, bg=BG)
    controls.pack(fill="x", pady=(18, 0))

    def button(label, fn, primary):
        widget = tk.Button(
            controls,
            text=label,
            command=fn,
            relief="flat",
            cursor="hand2",
            padx=14,
            pady=8,
            font=("Segoe UI", 10, "bold"),
            fg=BG if primary else TEXT,
            bg=ACCENT if primary else PANEL,
            activebackground="#d4fff4",
            activeforeground=BG,
        )
        widget.pack(side="left", padx=(0, 8))
        return widget

    def open_dashboard():
        if not testing:
            webbrowser.open(address.get(), new=2)

    launch = button("Open dashboard", open_dashboard, True)
    launch.config(state="disabled")
    button("Stop and quit", root.destroy, False)
    root.update_idletasks()
    with ExitStack() as stack:
        stack.enter_context(exclusive(home))
        url, process, thread = services(stack, home)
        status.set("Monitoring service is running")
        address.set(url)
        launch.config(state="normal")
        launch.focus_set()
        if testing:
            Path("pulse-test.url").write_text(url, encoding="ascii")
            root.after(120000, root.destroy)
        else:
            root.after(250, open_dashboard)

        def refresh():
            if testing and Path("pulse-test.stop").exists():
                root.destroy()
                return
            if not process.is_alive() or not thread.is_alive():
                status.set("Service interrupted. Restart Pulse.")
            root.after(250 if testing else 2500, refresh)

        root.after(250, refresh)
        root.mainloop()


def main():
    import tkinter as tk
    from tkinter import messagebox

    testing = sys.argv[1:] == ["--smoke-test"]
    home = (Path.cwd() / "test-home") if testing else Path(os.environ["LOCALAPPDATA"]) / "Pulse2"
    try:
        root = tk.Tk()
        root.withdraw()
        if not testing:
            root.deiconify()
        controller(root, testing, home)
    except Exception as exc:
        if testing:
            import traceback

            Path("pulse-test.error").write_text(traceback.format_exc(), encoding="utf-8")
            raise SystemExit(1) from exc
        reason = (
            str(exc)
            if isinstance(exc, RuntimeError)
            else "Check that Pulse has access to its local files and restart it."
        )
        messagebox.showerror("Pulse 2.0 could not start", reason)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    mp.freeze_support()
    main()
