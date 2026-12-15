from fastapi import FastAPI
from pydantic import BaseModel
from core.database import init_db, semantic_search_memory
from core.brain import think, summarize_memory_answer, get_embedding

app = FastAPI(title='ABED AI API')
class Req(BaseModel):
    prompt: str

@app.on_event('startup')
def start(): init_db()

@app.get('/health')
def health(): return {'status': 'online'}

@app.post('/api/v1/chat')
def chat(r: Req):
    d = think(r.prompt)
    if d.get('intent') == 'search_memory':
        q = d.get('query') or r.prompt
        recs = semantic_search_memory(get_embedding(q), q, 5)
        return {'reply': summarize_memory_answer(r.prompt, recs) if recs else 'No match.'}
    return d