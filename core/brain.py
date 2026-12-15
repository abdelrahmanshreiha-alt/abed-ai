import asyncio
import json
import os
import tempfile
import threading
import time
from typing import Dict, Any, Optional, List
import numpy as np
import requests
import sounddevice as sd
from scipy.io.wavfile import write as write_wav
from dotenv import load_dotenv

load_dotenv(override=True)

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
_EMBED_MODEL = None
_CHAT_HISTORY: List[Dict[str, str]] = []

HALLUCINATIONS = {
    "", ".", "..", "...", "thank you", "thank you.", "thanks", "thanks.",
    "i give up", "i give up.", "you", "bye", "bye.", "okay", "ok",
    "شكراً", "شكرا", "اشتركوا في القناة", "ترجمة"
}

SYSTEM_PROMPT = """أنت ABED، مساعد ذكاء اصطناعي شخصي وأنيق على نظام ويندوز صممه عبد الرحمن.
- تحدث باللهجة اللبنانية الطبيعية والودودة، وبإيجاز وذكاء.
- إذا كان كلام المستخدم مجرد تحية أو دردشة (مثل: هاي، كيفك، شو الأخبار)، اجعل intent = "chat" ورد بلباقة وطبيعية بدون تنفيذ أي أمر.
- لا تستخدم intent = "actions" إلا إذا طلب المستخدم فعلاً تنفيذ مهمة واضحة على الجهاز (فتح برنامج، بحث، فحص رام، تغيير صوت، نقر على زر، تنظيم ملفات).

أرجع JSON حصراً بالشكل التالي:
{
  "intent": "search_memory | start_study | end_study | actions | chat",
  "query": "سؤال البحث في الذاكرة إن وجد",
  "topic": "موضوع الدراسة إن وجد",
  "steps": [
    {
      "action": "open_app | web_search | click_text | volume | type_text | check_ram | kill_process | organize_downloads | system_info",
      "target": "اسم البرنامج أو النص للنقر أو اتجاه الصوت (up/down/mute/play) أو المنصة (google/youtube)",
      "query": "كلمة البحث على الويب"
    }
  ],
  "reply": "ردك الطبيعي واللبق باللهجة اللبنانية"
}"""


def get_embedding(text: str) -> Optional[List[float]]:
    global _EMBED_MODEL
    if not text or len(text.strip()) < 5:
        return None
    try:
        if _EMBED_MODEL is None:
            from fastembed import TextEmbedding
            _EMBED_MODEL = TextEmbedding(model_name="BAAI/bge-small-en-v1.5")
        vecs = list(_EMBED_MODEL.embed([text[:1000]]))
        return vecs[0].tolist() if vecs else None
    except Exception:
        return None


_VOICE_MUTED = False

def toggle_voice_mute() -> bool:
    global _VOICE_MUTED
    _VOICE_MUTED = not _VOICE_MUTED
    return _VOICE_MUTED

def speak_text_async(text: str) -> None:
    """بث الصوت مباشرة في الذاكرة (RAM) بأقل تأخير ممكن بدون حفظ ملفات مؤقتة."""
    if _VOICE_MUTED:
        return
    def _run():
        try:
            import io, edge_tts, pygame
            clean_txt = text.replace("*", "").replace("#", "").strip()
            if not clean_txt or len(clean_txt) > 300:
                return

            async def _gen_bytes() -> bytes:
                has_arabic = any("\u0600" <= c <= "\u06FF" for c in clean_txt)
                voice = "ar-AE-HamdanNeural" if has_arabic else "en-US-AndrewNeural"
                comm = edge_tts.Communicate(clean_txt, voice, rate="+12%")
                buf = io.BytesIO()
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        buf.write(chunk["data"])
                return buf.getvalue()

            loop = asyncio.new_event_loop()
            audio_data = loop.run_until_complete(_gen_bytes())
            loop.close()

            if not audio_data:
                return
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=24000)
            pygame.mixer.music.load(io.BytesIO(audio_data))
            pygame.mixer.music.play()
        except Exception:
            pass
    threading.Thread(target=_run, daemon=True).start()

_AUDIO_STREAM = None
_AUDIO_CHUNKS = []

def start_voice_recording() -> bool:
    global _AUDIO_STREAM, _AUDIO_CHUNKS
    if _AUDIO_STREAM is not None:
        return False
    _AUDIO_CHUNKS = []
    def callback(indata, frames, time_info, status):
        _AUDIO_CHUNKS.append(indata.copy())
    _AUDIO_STREAM = sd.InputStream(samplerate=16000, channels=1, dtype="int16", callback=callback)
    _AUDIO_STREAM.start()
    return True

def stop_voice_recording() -> str:
    global _AUDIO_STREAM, _AUDIO_CHUNKS
    if _AUDIO_STREAM is None:
        return ""
    # انتظار 0.35 ثانية إضافية حتى لا ينقص آخر حرف عند الضغط على الإيقاف
    time.sleep(0.35)
    try:
        _AUDIO_STREAM.stop()
        _AUDIO_STREAM.close()
    except Exception:
        pass
    _AUDIO_STREAM = None

    if not _AUDIO_CHUNKS or not GROQ_API_KEY:
        return ""

    recording = np.concatenate(_AUDIO_CHUNKS, axis=0)
    _AUDIO_CHUNKS = []

    rms = float(np.sqrt(np.mean(recording.astype(np.float32) ** 2)))
    if rms < 45.0:
        return ""

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = tmp.name
    write_wav(tmp_path, 16000, recording)

    try:
        with open(tmp_path, "rb") as audio_file:
            resp = requests.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                files={"file": ("voice.wav", audio_file, "audio/wav")},
                data={
                    "model": "whisper-large-v3-turbo",
                    "prompt": "هاي كيفك، مرحبا عبد، شو الأخبار، تمام الحمد لله، افتح Chrome، افتح YouTube، وطي الصوت، شوف الرام، بلش دراسة، خلصت دراسة."
                },
                timeout=10
            )
        if resp.status_code == 200:
            text = resp.json().get("text", "").strip()
            if text.lower().strip(" ?!.,") in HALLUCINATIONS or len(text) < 2:
                return ""
            return text
        return ""
    except Exception:
        return ""
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def _parse_json_safely(raw_text: str) -> Dict[str, Any]:
    clean = raw_text.strip()
    if clean.startswith("```"):
        parts = clean.split("```")
        clean = parts[1] if len(parts) > 1 else clean
        if clean.startswith("json"):
            clean = clean[4:]
    return json.loads(clean.strip())


def think(user_message: str) -> Dict[str, Any]:
    global _CHAT_HISTORY
    if not GROQ_API_KEY:
        return {"intent": "chat", "steps": [], "reply": "مفتاح Groq غير موجود."}

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(_CHAT_HISTORY[-4:])
    messages.append({"role": "user", "content": user_message})

    for model_name in ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"]:
        try:
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
                json={
                    "model": model_name,
                    "messages": messages,
                    "temperature": 0.25,
                    "max_tokens": 300,
                    "response_format": {"type": "json_object"}
                },
                timeout=10
            )
            if resp.status_code == 200:
                parsed = _parse_json_safely(resp.json()["choices"][0]["message"]["content"])
                reply = parsed.get("reply", "")
                _CHAT_HISTORY.append({"role": "user", "content": user_message})
                _CHAT_HISTORY.append({"role": "assistant", "content": reply})
                return parsed
        except Exception:
            continue

    return {"intent": "chat", "steps": [], "reply": "صار بطء خفيف بالشبكة، جرب مرة تانية."}


def summarize_memory_answer(user_question: str, memory_records: list) -> str:
    formatted = "\n".join([f"- ({r['window_title']}): {r['extracted_text'][:400]}" for r in memory_records])
    prompt = f"سأل المستخدم: '{user_question}'\nذاكرة الشاشة:\n{formatted}\nأجب باللهجة اللبنانية باختصار شديد."
    try:
        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
            json={"model": "llama-3.3-70b-versatile", "messages": [{"role": "user", "content": prompt}], "temperature": 0.3, "max_tokens": 250},
            timeout=10
        )
        if resp.status_code == 200:
            return resp.json()["choices"][0]["message"]["content"]
    except Exception:
        pass
    return formatted


def generate_study_quiz(study_notes: str) -> str:
    prompt = f"لخّص باللهجة اللبنانية أهم 3 أفكار واكتب 3 أسئلة كويز ذكية من هذه الدراسة:\n{study_notes[:4500]}"
    try:
        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
            json={"model": "llama-3.3-70b-versatile", "messages": [{"role": "user", "content": prompt}], "temperature": 0.4},
            timeout=12
        )
        if resp.status_code == 200:
            return resp.json()["choices"][0]["message"]["content"]
    except Exception:
        pass
    return "تعذر توليد الاختبار حالياً."