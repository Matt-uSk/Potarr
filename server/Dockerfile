FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/config
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY static ./static
COPY locales ./locales
COPY run.py .
VOLUME ["/config"]
EXPOSE 7676
# UN seul worker : les essaims du tracker vivent en mémoire.
CMD ["gunicorn", "-w", "1", "--threads", "16", "--timeout", "60", "-b", "0.0.0.0:7676", "run:app"]
