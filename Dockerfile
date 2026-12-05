FROM python:3.12-slim
# pypdf: PDFs (Canvas syllabi, research sources, library). faster-whisper: local speech-to-text for voice messages.
RUN pip install --no-cache-dir pypdf==5.1.0 faster-whisper==1.2.1
WORKDIR /app
COPY helper.py dashboard.html ./
ENV PYTHONUNBUFFERED=1 HF_HOME=/models HF_HUB_DISABLE_TELEMETRY=1
EXPOSE 8090
CMD ["python", "-I", "helper.py"]
