# kvl-tts: self-hosted Piper TTS (CPU only, no GPU or paid API). Internal network only.
FROM python:3.11-slim
ENV PIP_NO_CACHE_DIR=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt pytest==8.3.5 httpx==0.28.1
# Built-in voices are baked in (licence-labelled in kvl_tts/voices.py; non-commercial).
COPY fetch_voices.py .
RUN python fetch_voices.py
COPY kvl_tts ./kvl_tts
COPY tests ./tests
RUN useradd --uid 10001 --create-home tts && mkdir -p /data/voices && chown tts /data/voices
USER tts
EXPOSE 8100
HEALTHCHECK --interval=15s --timeout=3s --retries=10 CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8100/health', timeout=2).status == 200 else 1)"
CMD ["uvicorn", "kvl_tts.main:app", "--host", "0.0.0.0", "--port", "8100", "--workers", "1"]
