#!/usr/bin/env python3
"""
Serveur local pour YouTube MindMap.
Installe les dépendances : pip install flask flask-cors google-api-python-client youtube-transcript-api openai
Lance : python server.py
Puis ouvre : http://localhost:5000
"""

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import TranscriptsDisabled, NoTranscriptFound
import openai
import os, re, json

app = Flask(__name__, static_folder='.')
CORS(app)

def extract_video_id(url):
    m = re.search(r'(?:v=|youtu\.be/|embed/)([a-zA-Z0-9_-]{11})', url)
    return m.group(1) if m else None

def get_transcript(video_id):
    """Récupère la transcription, préfère FR puis EN puis auto-traduit."""
    try:
        transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)
        # Priorité : FR manuel > FR auto > EN manuel > EN auto > autre
        for lang in ['fr', 'en']:
            try:
                t = transcript_list.find_transcript([lang])
                entries = t.fetch()
                text = ' '.join(e['text'] for e in entries)
                return text[:14000], t.language_code
            except NoTranscriptFound:
                continue
        # Fallback : première dispo
        t = next(iter(transcript_list))
        entries = t.fetch()
        text = ' '.join(e['text'] for e in entries)
        return text[:14000], t.language_code
    except TranscriptsDisabled:
        return None, None
    except Exception as e:
        return None, str(e)

@app.route('/')
def index():
    return send_from_directory('.', 'index.html')

@app.route('/api/analyze', methods=['POST'])
def analyze():
    data = request.json
    url = data.get('url', '').strip()
    api_key = data.get('apiKey', '').strip()

    if not url or not api_key:
        return jsonify({'error': 'URL et clé OpenAI requis'}), 400

    video_id = extract_video_id(url)
    if not video_id:
        return jsonify({'error': 'URL YouTube non reconnue'}), 400

    transcript, lang = get_transcript(video_id)
    if not transcript:
        return jsonify({'error': f'Pas de sous-titres disponibles pour cette vidéo. ({lang})'}), 400

    lang_note = ''
    if lang and lang != 'fr':
        lang_note = f'La transcription est en "{lang}". Traduis tous les labels et insights en français.'

    prompt = f"""Tu es un expert en extraction de connaissances. Analyse cette transcription de vidéo YouTube et génère une carte mentale structurée.

OBJECTIF : extraire uniquement les insights à forte valeur ajoutée, mémorables et actionnables.

RÈGLES :
- 4 à 6 grands thèmes (branches)
- 3 à 5 insights par thème (feuilles)
- Chaque label de branche : 2-4 mots, percutants
- Chaque label d'insight : max 10 mots, formulation directe et non-évidente
- Chaque détail d'insight : 2-3 phrases concrètes et actionnables
- {lang_note if lang_note else "Réponds en français."}
- Génère un titre court (max 8 mots) résumant le sujet

Réponds UNIQUEMENT en JSON valide, aucun markdown, aucun backtick :
{{
  "title": "...",
  "lang_source": "{lang or 'unknown'}",
  "branches": [
    {{
      "label": "...",
      "leaves": [
        {{ "label": "...", "detail": "..." }}
      ]
    }}
  ]
}}

Transcription :
{transcript}"""

    client = openai.OpenAI(api_key=api_key)
    resp = client.chat.completions.create(
        model='gpt-4o-mini',
        messages=[{'role': 'user', 'content': prompt}],
        temperature=0.35,
        max_tokens=2000
    )
    raw = resp.choices[0].message.content.strip()
    raw = raw.replace('```json', '').replace('```', '').strip()
    result = json.loads(raw)
    return jsonify(result)

if __name__ == '__main__':
    print("\n✅  Serveur démarré → http://localhost:5000\n")
    app.run(port=5000, debug=False)
