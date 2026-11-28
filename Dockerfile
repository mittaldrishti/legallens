FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HOST=0.0.0.0 PORT=8000
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr poppler-utils && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt requirements-extra.txt ./
RUN pip install -r requirements-extra.txt
COPY . .
EXPOSE 8000
VOLUME ["/app/data"]
CMD ["python", "server.py"]
