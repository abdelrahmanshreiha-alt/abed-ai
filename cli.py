import asyncio
import mss
import imagehash
from PIL import Image
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt, Confirm

from core.database import (
    init_db, search_memory, start_study_session,
    get_active_session_id, end_study_session, save_or_update_capture
)
from core.watcher import get_active_window_info, is_sensitive_window, extract_text_fast
from core.brain import think, summarize_memory_answer, generate_study_quiz
from core.os_tools import (
    get_top_ram_processes, kill_target_process,
    organize_downloads_folder, get_system_health
)

console = Console()


async def silent_watcher(interval: int = 3) -> None:
    last_hash = None
    last_title = None
    while True:
        try:
            title, proc_name = get_active_window_info()
            if not is_sensitive_window(title):
                with mss.MSS() as sct:
                    sct_img = sct.grab(sct.monitors[1])
                    img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
                tiny = img.resize((64, 64), Image.Resampling.NEAREST)
                curr_hash = str(imagehash.phash(tiny))

                if last_hash == curr_hash and last_title == title:
                    save_or_update_capture(title, proc_name, "", curr_hash, interval)
                else:
                    text = await extract_text_fast(img)
                    if len(text) > 15:
                        save_or_update_capture(title, proc_name, text, curr_hash, interval)
                        last_hash = curr_hash
                        last_title = title
        except Exception:
            pass
        await asyncio.sleep(interval)


async def handle_user_input(user_msg: str) -> None:
    decision = await asyncio.to_thread(think, user_msg)
    intent = decision.get("intent", "chat")
    params = decision.get("parameters", {})
    reply = decision.get("reply", "")
    engine = decision.get("_engine", "")

    console.print(f"[bold cyan]Nadroos[/bold cyan] [dim]({engine})[/dim]: {reply}")

    if intent == "search_memory":
        query = params.get("query") or user_msg
        records = search_memory(query, limit=5)
        if not records:
            console.print(f"[yellow]ما لقيت شي بذاكرة الشاشة عن '{query}'. جرب كلمة تانية بالإنجليزي.[/yellow]")
        else:
            answer = await asyncio.to_thread(summarize_memory_answer, user_msg, records)
            console.print(Panel(answer, title=f"ذاكرة الشاشة ({query})", border_style="green"))

    elif intent == "start_study":
        topic = params.get("topic") or "Study Session"
        sid = start_study_session(topic)
        console.print(Panel(
            f"تم تفعيل وضع الدراسة (Session #{sid} - {topic}).\n"
            f"افتح ملف الـ PDF أو المحاضرة وبلش اقرأ، وأنا رح راقب الصفحات اللي بتوقف عندها.",
            border_style="blue"
        ))

    elif intent == "end_study":
        sid = get_active_session_id()
        if not sid:
            console.print("[yellow]ما في جلسة دراسة شغالة حالياً! قلي 'بلش دراسة' الأول.[/yellow]")
        else:
            captures = end_study_session(sid)
            if not captures:
                console.print("[yellow]انتهت الجلسة بس ما لحقت لقط نصوص دراسية كافية.[/yellow]")
            else:
                notes = "\n\n".join([
                    f"[مدة القراءة: {c['dwell_seconds']} ثانية | {c['window_title']}]\n{c['extracted_text']}"
                    for c in captures
                ])
                console.print("[dim]عم حلل الصفحات اللي ركزت عليها وجهزلك الملخص والأسئلة...[/dim]")
                quiz = await asyncio.to_thread(generate_study_quiz, notes)
                console.print(Panel(quiz, title="تقرير الدراسة والاختبار السريع", border_style="magenta"))

    elif intent == "os_action":
        action = params.get("action", "")
        target = params.get("target", "")

        if action == "check_ram":
            console.print(Panel(get_top_ram_processes(), title="استهلاك الذاكرة", border_style="yellow"))
        elif action == "system_info":
            console.print(Panel(get_system_health(), title="حالة النظام", border_style="cyan"))
        elif action == "kill_process":
            if Confirm.ask(f"[bold red]تأكيد:[/bold red] متأكد بدك تسكر برنامج [bold]{target}[/bold]؟"):
                res = kill_target_process(target)
                console.print(f"[green]{res}[/green]")
            else:
                console.print("[dim]تم إلغاء الأمر.[/dim]")
        elif action == "organize_downloads":
            if Confirm.ask("[bold yellow]تأكيد:[/bold yellow] بدك رتب كل ملفات مجلد Downloads بمجلدات حسب نوعها؟"):
                res = organize_downloads_folder()
                console.print(f"[green]{res}[/green]")
            else:
                console.print("[dim]تم إلغاء الترتيب.[/dim]")


async def main() -> None:
    init_db()
    console.print(Panel.fit(
        "[bold green]Nadroos OS — مساعدك الشخصي الذكي[/bold green]\n"
        "احكي معي باللبناني، الأرابيزي، أو الإنجليزي (اكتب [bold]exit[/bold] للخروج)\n"
        "[dim]مراقب الشاشة شغال بالخلفية بصمت...[/dim]",
        border_style="green"
    ))

    watcher_task = asyncio.create_task(silent_watcher(interval=3))

    try:
        while True:
            user_input = await asyncio.to_thread(Prompt.ask, "\n[bold yellow]أنت[/bold yellow]")
            if not user_input.strip():
                continue
            if user_input.strip().lower() in {"exit", "quit", "bye"}:
                console.print("[cyan]يعطيك العافية عبد الرحمن! بشوفك بعدين.[/cyan]")
                break
            await handle_user_input(user_input.strip())
    finally:
        watcher_task.cancel()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nExited.")