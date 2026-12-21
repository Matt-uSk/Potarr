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
EXPOSE 7677
# un seul worker : les boucles de fond (synchro, préparation, tâches) vivent dans le processus
CMD ["gunicorn", "-w", "1", "--threads", "8", "--timeout", "120", "-b", "0.0.0.0:7677", "run:app"]
