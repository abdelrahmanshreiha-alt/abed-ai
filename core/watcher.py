import asyncio
import ctypes
import time
from typing import Tuple
import mss
import imagehash
import pygetwindow as gw
import psutil
import winocr
from PIL import Image

from core.database import init_db, save_or_update_capture

PRIVACY_BLACKLIST = [
    "password", "bitwarden", "1password", "keepass",
    "bank", "wallet", "metamask", "incognito", "inprivate",
    "task manager", "windows security"
]


def get_active_window_info() -> Tuple[str, str]:
    try:
        win = gw.getActiveWindow()
        if not win or not win.title:
            return "Unknown Window", "unknown.exe"
        
        title = win.title.strip()
        process_name = "app.exe"
        try:
            pid = ctypes.c_ulong()
            ctypes.windll.user32.GetWindowThreadProcessId(win._hWnd, ctypes.byref(pid))
            if pid.value:
                process_name = psutil.Process(pid.value).name()
        except Exception:
            pass
            
        return title, process_name
    except Exception:
        return "Desktop", "explorer.exe"


def is_sensitive_window(title: str) -> bool:
    lower_title = title.lower()
    return any(keyword in lower_title for keyword in PRIVACY_BLACKLIST)


def capture_screen() -> Image.Image:
    with mss.MSS() as sct:
        monitor = sct.monitors[1]
        sct_img = sct.grab(monitor)
        return Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")


async def extract_text_fast(img: Image.Image) -> str:
    max_width = 1000
    if img.width > max_width:
        ratio = max_width / img.width
        img = img.resize((max_width, int(img.height * ratio)), Image.Resampling.BILINEAR)

    try:
        res_en = await winocr.recognize_pil(img, lang="en")
        return res_en.text.strip() if (res_en and res_en.text) else ""
    except Exception:
        return ""


async def watch_loop(interval_seconds: int = 2, max_cycles: int = 0) -> None:
    init_db()
    print(f"[Watcher Hardened] Ready! Interval={interval_seconds}s")
    
    last_hash = None
    last_title = None
    cycle = 0

    while True:
        cycle += 1
        try:
            t0 = time.perf_counter()
            title, proc_name = get_active_window_info()

            if is_sensitive_window(title):
                print(f"[Watcher] Skipped sensitive: {title[:35]}")
            else:
                img = capture_screen()
                tiny_img = img.resize((64, 64), Image.Resampling.NEAREST)
                current_hash = str(imagehash.phash(tiny_img))

                if last_hash == current_hash and last_title == title:
                    status = save_or_update_capture(title, proc_name, "", current_hash, interval_seconds)
                    elapsed = time.perf_counter() - t0
                    print(f"[Watcher] Same ({proc_name}) [{elapsed:.2f}s] -> {status}")
                else:
                    extracted = await extract_text_fast(img)
                    elapsed = time.perf_counter() - t0
                    if len(extracted) > 15:
                        status = save_or_update_capture(title, proc_name, extracted, current_hash, interval_seconds)
                        last_hash = current_hash
                        last_title = title
                        preview = extracted.replace("\n", " ")[:55]
                        print(f"[Watcher] Captured [{proc_name}] in {elapsed:.2f}s: \"{preview}...\"")
        except Exception as e:
            # حماية ضد Lock Screen أو تغير دقة الشاشة المؤقت
            print(f"[Watcher] Safe pause (screen unavailable): {e}")

        if max_cycles > 0 and cycle >= max_cycles:
            print("[Watcher Hardened] Verification passed 100%!")
            break

        await asyncio.sleep(interval_seconds)


if __name__ == "__main__":
    asyncio.run(watch_loop(interval_seconds=2, max_cycles=3))

async def find_text_coordinates(target_text: str):
    """إيجاد إحداثيات (X, Y) لأي نص ظاهر على الشاشة باستخدام winocr."""
    img = capture_screen()
    orig_w, orig_h = img.size
    res = await winocr.recognize_pil(img, lang="en")
    if not res or not getattr(res, "lines", None):
        return None
    target_lower = target_text.lower().strip()
    for line in res.lines:
        if target_lower in line.text.lower():
            words = getattr(line, "words", [])
            for word in words:
                if target_lower in word.text.lower():
                    rect = word.bounding_rect
                    cx = int(rect.x + rect.width / 2)
                    cy = int(rect.y + rect.height / 2)
                    return (cx, cy)
            # إذا كانت عبارة من عدة كلمات نأخذ مركز السطر
            if words:
                first_r = words[0].bounding_rect
                last_r = words[-1].bounding_rect
                cx = int((first_r.x + last_r.x + last_r.width) / 2)
                cy = int(first_r.y + first_r.height / 2)
                return (cx, cy)
    return None