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
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (home / "desktop.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Pulse is already running. Stop the other version first.") from exc
        yield


def scheduler(home, stop, ready, notifications):
    configure(home)
    from django.contrib.sessions.models import Session
    from django.db import close_old_connections
    from django.utils.timezone import now

    from monitor import channels
    from monitor.models import Throttle
    from monitor.worker import tick

    channels.DESKTOP = notifications

    parent = mp.parent_process()
    cleanup = 0
    while parent and parent.is_alive() and not stop.is_set():
        if time.monotonic() >= cleanup:
            Session.objects.filter(expire_date__lt=now()).delete()
            Throttle.objects.filter(until__lt=now()).delete()
            cleanup = time.monotonic() + 3600
        ready.set()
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


def services(stack, home, notifications):
    configure(home)
    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application
    from django.db import connections
    from django.db.migrations.executor import MigrationExecutor
    from waitress import create_server, wasyncore

    from monitor.__main__ import check_existing, copy_database

    check_existing(home / "v2.sqlite3")
    if (home / "v2.sqlite3").is_file():
        executor = MigrationExecutor(connections["default"])
        if executor.migration_plan(executor.loader.graph.leaf_nodes()):
            copy_database(home / "v2.sqlite3", home / f"pre-2.1-{time.time_ns()}.sqlite3")
        connections.close_all()
    call_command("migrate", verbosity=0, interactive=False)
    connections.close_all()
    stop, ready = mp.Event(), mp.Event()
    process = mp.Process(target=scheduler, args=(home, stop, ready, notifications), daemon=True)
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

    root.title("Pulse 2.1")
    root.resizable(False, False)
    root.configure(bg=BG, padx=26, pady=24)
    icon = BASE / "pulse.ico"
    if os.name == "nt" and icon.is_file():
        root.iconbitmap(str(icon))
    title = tk.Frame(root, bg=BG)
    title.pack(fill="x")
    symbol = tk.Canvas(title, width=40, height=40, bg=BG, highlightthickness=0)
    symbol.pack(side="left", padx=(0, 10))
    symbol.create_line(1, 22, 9, 22, 15, 7, 23, 33, 29, 17, 32, 22, 39, 22, fill=ACCENT, width=3)
    tk.Label(title, text="Pulse 2.1", font=("Segoe UI", 20, "bold"), fg=TEXT, bg=BG).pack(side="left")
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
        import queue

        notifications = mp.Queue(maxsize=32)
        stack.callback(notifications.close)
        url, process, thread = services(stack, home, notifications)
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
            try:
                message = notifications.get_nowait()
            except queue.Empty:
                pass
            else:
                card = tk.Toplevel(root)
                card.title("Pulse · Notification")
                card.attributes("-topmost", True)
                card.configure(bg=PANEL, padx=20, pady=16)
                tk.Label(
                    card,
                    text=message,
                    bg=PANEL,
                    fg=ACCENT,
                    wraplength=320,
                    justify="left",
                    font=("Segoe UI", 11, "bold"),
                ).pack()
                card.update_idletasks()
                card.geometry(f"+{max(0, root.winfo_screenwidth() - card.winfo_reqwidth() - 30)}+40")
                card.after(10000, card.destroy)
            if testing and Path("pulse-test.stop").exists():
                root.destroy()
                return
            if not process.is_alive() or not thread.is_alive():
                status.set("Service interrupted. Restart Pulse.")
            root.after(250 if testing else 2500, refresh)

        root.after(250, refresh)
        root.mainloop()


def self_test(lab=False):
    import hashlib
    import tempfile
    import urllib.request
    from types import SimpleNamespace

    with tempfile.TemporaryDirectory(prefix="pulse-self-test-") as tmp, ExitStack() as stack:
        home = Path(tmp)
        stack.enter_context(exclusive(home))
        notices = mp.Queue(maxsize=4)
        stack.callback(notices.close)
        url, process, thread = services(stack, home, notices)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for route in ("health/", "login/", "static/app.css", "source/"):
            with opener.open(url + route, timeout=15) as res:
                body = res.read()
                if not body or res.status != 200:
                    raise RuntimeError("Desktop service failed.")
                if (
                    route == "source/"
                    and hashlib.sha256(body).hexdigest()
                    != Path(os.environ["PULSE_V2_SOURCE"])
                    .with_suffix(".zip.sha256")
                    .read_text()
                    .split()[0]
                ):
                    raise RuntimeError("Missing corresponding source.")
        if not thread.is_alive() or not process.is_alive():
            raise RuntimeError("Desktop worker unavailable.")
        if lab:
            from monitor.lab import run

            result = run(
                SimpleNamespace(url="https://example.invalid/", baseline=b""),
                "<!doctype html><html lang='en'><head><title>Studio</title></head><body><main><h1>Studio</h1></main></body></html>",
                {},
            )
            if not result or not result["png"] or not result["metrics"]["version"]:
                raise RuntimeError("Embedded Lighthouse failed.")


def main():
    import tkinter as tk
    from tkinter import messagebox

    if sys.argv[1:] in (["--self-test"], ["--lab-test"]):
        try:
            self_test(sys.argv[1] == "--lab-test")
        except Exception:
            if sys.stderr:
                import traceback

                traceback.print_exc()
            raise SystemExit(1) from None
        return
    testing = sys.argv[1:] == ["--smoke-test"]
    if testing:
        home = Path.cwd() / "test-home"
    elif os.name == "nt":
        home = Path(os.environ["LOCALAPPDATA"]) / "Pulse2"
    elif sys.platform == "darwin":
        home = Path.home() / "Library/Application Support/Pulse2"
    else:
        home = Path(os.getenv("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "Pulse2"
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
        messagebox.showerror("Pulse 2.1 could not start", reason)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    mp.freeze_support()
    main()
