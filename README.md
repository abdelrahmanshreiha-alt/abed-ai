# ABED - Hybrid Edge-Cloud AI Desktop Companion

Lightweight Windows AI desktop assistant combining local CPU-only semantic screen memory (winocr + fastembed ONNX + SQLite) with Groq LLM reasoning, FastAPI backend, and bilingual voice control (Alt+Space).

## Run
1. pip install -r requirements.txt
2. Add GROQ_API_KEY in .env
3. python app_gui.py or uvicorn api.server:app --reload

Author: Abdelrahman Shreiha
