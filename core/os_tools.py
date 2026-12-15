import os
import shutil
import subprocess
import webbrowser
from pathlib import Path
from typing import List, Dict, Tuple
import psutil
import pyautogui

pyautogui.FAILSAFE = True

PROTECTED_PROCESSES = {
    "system", "idle", "smss.exe", "csrss.exe", "wininit.exe",
    "services.exe", "lsass.exe", "svchost.exe", "explorer.exe",
    "dwm.exe", "python.exe", "pythonw.exe", "windowsterminal.exe", "code.exe"
}

APP_SHORTCUTS = {
    "chrome": "chrome",
    "google chrome": "chrome",
    "vscode": "code",
    "vs code": "code",
    "code": "code",
    "notepad": "notepad",
    "calculator": "calc",
    "calc": "calc",
    "explorer": "explorer",
    "files": "explorer",
    "settings": "ms-settings:",
    "cmd": "cmd",
    "terminal": "wt"
}


def open_application(app_name: str) -> str:
    clean = app_name.lower().strip()
    cmd = APP_SHORTCUTS.get(clean, clean)
    try:
        if cmd.startswith("http") or cmd.startswith("ms-"):
            webbrowser.open(cmd)
        else:
            subprocess.Popen(f"start {cmd}", shell=True)
        return f"فتحتلك {app_name}."
    except Exception as e:
        return f"ما قدرت افتح {app_name}: {e}"


def search_web(query: str, platform: str = "google") -> str:
    q = query.strip().replace(" ", "+")
    if "youtube" in platform.lower():
        url = f"https://www.youtube.com/results?search_query={q}"
    else:
        url = f"https://www.google.com/search?q={q}"
    webbrowser.open(url)
    return f"فتحت البحث عن '{query}' على {platform}."


def control_media_or_volume(cmd: str) -> str:
    c = cmd.lower().strip()
    if "up" in c or "ارفع" in c or "علي" in c:
        for _ in range(5):
            pyautogui.press("volumeup")
        return "رفعت الصوت."
    elif "down" in c or "وطي" in c or "خفض" in c:
        for _ in range(5):
            pyautogui.press("volumedown")
        return "وطّيت الصوت."
    elif "mute" in c or "كتم" in c or "اسكت" in c:
        pyautogui.press("volumemute")
        return "عملت كتم/إلغاء كتم للصوت."
    elif "pause" in c or "play" in c or "وقف" in c or "شغل" in c:
        pyautogui.press("playpause")
        return "تم إيقاف/تشغيل الوسائط."
    return "تم تنفيذ أمر الصوت."


def type_text_on_screen(text: str) -> str:
    pyautogui.write(text, interval=0.02)
    return f"كتبت النص المطلوب على الشاشة."


def get_top_ram_processes(limit: int = 6) -> str:
    procs: List[Tuple[str, float]] = []
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            mem_mb = p.info["memory_info"].rss / (1024 * 1024)
            if mem_mb > 30 and p.info["name"]:
                procs.append((p.info["name"], mem_mb))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    grouped: Dict[str, float] = {}
    for name, mem in procs:
        grouped[name] = grouped.get(name, 0.0) + mem

    sorted_procs = sorted(grouped.items(), key=lambda x: x[1], reverse=True)[:limit]
    ram = psutil.virtual_memory()
    lines = [
        f"إجمالي الرام المستخدم: {ram.percent}% ({ram.used / (1024**3):.1f} GB / {ram.total / (1024**3):.1f} GB)",
        "أكثر البرامج استهلاكاً للرام:"
    ]
    for idx, (name, mem_mb) in enumerate(sorted_procs, 1):
        lines.append(f"  {idx}. {name} -> {mem_mb:.0f} MB")
    return "\n".join(lines)


def kill_target_process(target_name: str) -> str:
    if not target_name:
        return "ما حددت اسم البرنامج."
    clean_target = target_name.lower().strip()
    if not clean_target.endswith(".exe"):
        clean_target += ".exe"
    if clean_target in PROTECTED_PROCESSES:
        return f"ممنوع إغلاق {clean_target} لحماية النظام!"

    killed_count = 0
    for p in psutil.process_iter(["name"]):
        try:
            if p.info["name"] and p.info["name"].lower() == clean_target:
                p.terminate()
                killed_count += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return f"تم إغلاق {clean_target} ({killed_count} عمليات)." if killed_count else f"ما لقيت {clean_target} شغال."


def organize_downloads_folder() -> str:
    downloads = Path.home() / "Downloads"
    if not downloads.exists():
        return "مجلد Downloads غير موجود."

    categories = {
        "PDFs_and_Docs": {".pdf", ".docx", ".doc", ".txt", ".pptx", ".xlsx", ".csv"},
        "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"},
        "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
        "Installers": {".exe", ".msi"},
        "Videos_and_Audio": {".mp4", ".mkv", ".mp3", ".wav"},
        "Code_and_Data": {".py", ".js", ".json", ".html", ".css", ".sql"}
    }

    moved_count = 0
    for item in downloads.iterdir():
        if item.is_file() and not item.name.startswith("."):
            ext = item.suffix.lower()
            dest_folder = next((f for f, exts in categories.items() if ext in exts), "Others")
            dest_dir = downloads / dest_folder
            dest_dir.mkdir(exist_ok=True)
            dest_path = dest_dir / item.name
            if dest_path.exists():
                dest_path = dest_dir / f"{item.stem}_copy{item.suffix}"
            shutil.move(str(item), str(dest_path))
            moved_count += 1

    return f"تم ترتيب {moved_count} ملف في Downloads!" if moved_count else "مجلد Downloads مرتب أصلاً."


def get_system_health() -> str:
    cpu = psutil.cpu_percent(interval=0.3)
    ram = psutil.virtual_memory()
    disk = psutil.disk_usage("C:\\")
    return (
        f"CPU: {cpu}% | RAM: {ram.percent}% ({ram.available / (1024**3):.1f} GB متاح) | "
        f"Disk C: {disk.free / (1024**3):.1f} GB فارغ"
    )

def click_on_screen_text(target_text: str) -> str:
    """البحث عن كلمة أو زر على الشاشة وتحريك الماوس للنقر عليه تلقائياً."""
    import asyncio
    from core.watcher import find_text_coordinates
    try:
        coords = asyncio.run(find_text_coordinates(target_text))
        if coords:
            pyautogui.moveTo(coords[0], coords[1], duration=0.25)
            pyautogui.click()
            return f"كبست على '{target_text}' (عند {coords[0]}, {coords[1]})."
        return f"ما لقيت كلمة '{target_text}' ظاهرة عالشاشة حالياً."
    except Exception as e:
        return f"تعذر النقر على '{target_text}': {e}"