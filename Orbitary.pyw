"""Orbitary: one app. Double-click to start (no console window). Starting it again just opens the window.
Starts the local server and Qwen4, opens the chat window, and keeps running until you press Turn off in the window."""
import json
import os
import subprocess
import sys
import threading
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import config  # noqa: E402

def already_running():
    try:
        with urllib.request.urlopen(config.APP_URL + "/api/ping", timeout=2) as r:
            return json.loads(r.read()).get("app") == "orbitary"
    except Exception:
        return False


def open_window():
    from app import window
    window.open_app(home())


def home():
    """The welcome and Setup until the AI is downloaded, then the main page. All in the same window."""
    from app import engine
    return config.APP_URL + ("" if engine.installed() and not config.DEMO else "/setup")


def show_running():
    """Started again (the taskbar icon, the desktop shortcut) while it's running: bring the running app's window back.
    It may still be opening, so give it a minute. Never open anything else: that put a web browser on the screen."""
    req = urllib.request.Request(config.APP_URL + "/api/open", data=b'{"page": "/today", "again": true}', method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=60).read()
    except Exception as e:
        config.log("the running Orbitary didn't answer:", type(e).__name__)


def start_workers():
    from app import agent, hotkeys, llm, research, schedule, telegram
    agent.expire_short_term()
    from app import engine, imagegen
    engine.new_version()
    imagegen.cleanup()                                                # an image program left over from a crash
    threading.Thread(target=llm.start, daemon=True).start()
    threading.Thread(target=telegram.worker, daemon=True).start()     # chat + approvals from the phone
    threading.Thread(target=schedule.worker, daemon=True).start()     # reminders, check-ins, Canvas alerts
    threading.Thread(target=research.worker, daemon=True).start()     # research briefs, one at a time
    threading.Thread(target=hotkeys.worker, daemon=True).start()      # Ctrl+Alt+S/E/D/R
    from app import watcher
    threading.Thread(target=watcher.worker, daemon=True).start()      # Autopilot (does nothing until turned on)
    from app import spotter
    threading.Thread(target=spotter.worker, daemon=True).start()      # Autopilot: reads what the watcher flags
    from app import notify
    notify.setup()                                                    # "Orbitary" notifications + their buttons
    notify.start_popups()                                             # Orbitary's own corner popups
    from app import planner
    threading.Thread(target=planner.worker, daemon=True).start()      # calendar copy, so times are picked instantly
    from app import people
    threading.Thread(target=people.worker, daemon=True).start()       # People: follow-ups, dates, event briefs
    from app import mail
    from app import tracking, meetings
    threading.Thread(target=tracking.worker, daemon=True).start()     # work log, deadline radar, subscriptions, where-was-I
    threading.Thread(target=meetings.worker, daemon=True).start()     # meeting prep, leave-by, join reminders
    threading.Thread(target=mail.worker, daemon=True).start()         # Email: sort, urgent pings, drafts (never sends)
    from app import habits
    threading.Thread(target=habits.worker, daemon=True).start()       # learns scheduling habits (while Autopilot is on)


def main():
    if already_running():
        show_running()
        return
    from app import net
    net.setup()                                                       # before anything goes online
    from app import jobs
    if config.DEMO:
        from app import demo
        demo.reset()                                                  # before anything opens the database
    jobs.setup()                                                      # everything it starts closes with it, even on a crash
    if config.DEMO:
        demo.start()
    from app import agent, llm, server, window
    app_window = window.webview_ok()
    window.MAIN["starting"] = app_window                              # anything that wants a window now waits for this one
    srv = server.serve()
    config.log("app started")
    if not config.DEMO:                                               # the demo shows the pages, nothing runs in the background
        start_workers()
        from app import setup, update
        threading.Thread(target=setup.carry_on, daemon=True).start()  # a download that was running when it closed
        threading.Thread(target=update.worker, daemon=True).start()   # looks for a new version once a day
    if app_window:                                                    # one real app window (one taskbar icon)
        def quit_watch():
            server.wait_for_quit()
            window.close_main()
        threading.Thread(target=quit_watch, daemon=True).start()
        try:
            window.run_main(home(), hidden="--no-window" in sys.argv,
                            minimized="--minimized" in sys.argv)      # runs until Quit; minimized when it starts with the PC
        except Exception as e:
            config.log("window: app window failed, using Chrome:", type(e).__name__, e)
            window.MAIN.update(win=None, starting=False)
            open_window()
        server.wait_for_quit()
    else:
        if "--no-window" not in sys.argv:
            open_window()
        server.wait_for_quit()
    config.log("turning off")
    srv.shutdown()
    llm.stop()
    from app import imagegen
    imagegen.shutdown()                                               # the Image maker, if it's on
    from app import capture, notify
    notify.stop_popups()
    capture.stop()                                                    # Autopilot's text reader
    try:
        from app import firefox
        firefox.stop()                                                # the hidden browser used for web research
    except Exception:
        pass
    config.log("turned off")
    os._exit(0)                                                       # the job closes anything still running (jobs.py)


if __name__ == "__main__":
    main()
