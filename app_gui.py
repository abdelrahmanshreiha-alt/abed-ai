import ctypes
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    ctypes.windll.user32.SetProcessDPIAware()
import asyncio, ctypes, threading, time
from pathlib import Path
import webview, mss, imagehash
from PIL import Image

try:
    import keyboard
    HAS_HOTKEY = True
except Exception:
    HAS_HOTKEY = False

from core.database import (
    init_db, semantic_search_memory, start_study_session,
    get_active_session_id, end_study_session, save_or_update_capture
)
from core.watcher import get_active_window_info, is_sensitive_window, extract_text_fast
from core.brain import (
    think, summarize_memory_answer, generate_study_quiz,
    start_voice_recording, stop_voice_recording, get_embedding, speak_text_async, toggle_voice_mute
)
from core.os_tools import (
    open_application, search_web, control_media_or_volume, type_text_on_screen,
    click_on_screen_text, get_top_ram_processes, kill_target_process,
    organize_downloads_folder, get_system_health
)

def get_sw() -> int:
    return ctypes.windll.user32.GetSystemMetrics(0)

def clip_round_region(w: int, h: int, radius: int = 44):
    try:
        hwnd = ctypes.windll.user32.FindWindowW(None, "ABED")
        if hwnd:
            pref = ctypes.c_int(2)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
    except Exception:
        pass

class IslandAPI:
    def __init__(self):
        self._w = None
        self.pw, self.ph = 205, 42
        self.ew, self.eh = 350, 385

    def set_window(self, w): self._w = w
    def close_window(self):
        if self._w: self._w.destroy()

    def resize_island(self, expanded: bool):
        if not self._w: return
        sw = get_sw()
        if expanded:
            self._w.move(int((sw - self.ew) / 2), 10)
            self._w.resize(self.ew, self.eh)
            clip_round_region(self.ew, self.eh, 48)
        else:
            self._w.move(int((sw - self.pw) / 2), 10)
            self._w.resize(self.pw, self.ph)
            clip_round_region(self.pw, self.ph, 42)

    def start_voice(self) -> bool: return start_voice_recording()
        def stop_voice(self) -> str: return stop_voice_recording()
    def toggle_mute(self) -> bool: return toggle_voice_mute()

    def execute_confirmed(self, action: str, target: str = "") -> str:
        if action == "kill_process": return kill_target_process(target)
        if action == "organize_downloads": return organize_downloads_folder()
        return "Done."

    def process_prompt(self, user_msg: str) -> dict:
        d = think(user_msg)
        intent = d.get("intent", "chat")
        reply = d.get("reply", "")
        steps = d.get("steps", [])
        out, confirm_action, target = reply, None, ""

        if intent == "search_memory":
            q = d.get("query") or user_msg
            q_vec = get_embedding(q)
            recs = semantic_search_memory(q_vec, q, limit=5)
            out += f"\n\n{summarize_memory_answer(user_msg, recs)}" if recs else f"\n\nما لقيت شي مرتبط بـ '{q}'."

        elif intent == "start_study":
            sid = start_study_session(d.get("topic") or "Focus")
            out += f"\n\n[Session #{sid}] بلّشت المراقبة."

        elif intent == "end_study":
            sid = get_active_session_id()
            caps = end_study_session(sid) if sid else []
            if caps:
                notes = "\n".join([f"[{c['dwell_seconds']}s] {c['extracted_text']}" for c in caps])
                out += f"\n\n{generate_study_quiz(notes)}"
            else:
                out += "\n\nما في بيانات دراسة كافية."

        elif intent == "actions":
            results = []
            for st in steps:
                act = st.get("action", "")
                tgt = st.get("target", "")
                if act == "open_app": results.append(open_application(tgt))
                elif act == "web_search": results.append(search_web(st.get("query", user_msg), tgt or "google"))
                elif act == "click_text": results.append(click_on_screen_text(tgt))
                elif act == "volume": results.append(control_media_or_volume(tgt))
                elif act == "type_text": results.append(type_text_on_screen(tgt))
                elif act == "check_ram": results.append(get_top_ram_processes())
                elif act == "system_info": results.append(get_system_health())
                elif act in {"kill_process", "organize_downloads"}:
                    confirm_action, target = act, tgt
            if results:
                out += "\n\n" + "\n".join(results)

        speak_text_async, toggle_voice_mute(reply)
        return {"text": out, "confirm_action": confirm_action, "target": target}

def bg_watch():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    async def run():
        lh, lt = None, None
        while True:
            try:
                title, proc = get_active_window_info()
                if "abed" not in title.lower() and not is_sensitive_window(title):
                    with mss.MSS() as sct:
                        s = sct.grab(sct.monitors[1])
                        img = Image.frombytes("RGB", s.size, s.bgra, "raw", "BGRX")
                    h = str(imagehash.phash(img.resize((64, 64), Image.Resampling.NEAREST)))
                    if lh == h and lt == title:
                        save_or_update_capture(title, proc, "", h, 3)
                    else:
                        txt = await extract_text_fast(img)
                        if len(txt) > 15:
                            emb = await asyncio.to_thread(get_embedding, txt)
                            save_or_update_capture(title, proc, txt, h, 3, emb)
                            lh, lt = h, title
            except Exception:
                pass
            await asyncio.sleep(3)
    loop.run_until_complete(run())

def setup_hotkey(win):
    if not HAS_HOTKEY: return
    try:
        keyboard.add_hotkey("alt+space", lambda: win.evaluate_js("voice()"))
    except Exception:
        pass

if __name__ == "__main__":
    init_db()
    threading.Thread(target=bg_watch, daemon=True).start()
    api = IslandAPI()
    sx = int((get_sw() - api.pw) / 2)
    win = webview.create_window(
        "ABED", url=(Path(__file__).parent / "ui" / "index.html").resolve().as_uri(),
        js_api=api, width=api.pw, height=api.ph, x=sx, y=10,
        frameless=True, easy_drag=True, on_top=True, background_color="#0e0e12"
    )
    api.set_window(win)
    setup_hotkey(win)

    def init_shape():
        for _ in range(8):
            time.sleep(0.15)
            clip_round_region(api.pw, api.ph, 42)

    threading.Thread(target=init_shape, daemon=True).start()
    webview.start()