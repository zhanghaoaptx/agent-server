FROM python:3.12-slim-bookworm

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8000 \
    HF_ENDPOINT=https://hf-mirror.com \
    PIP_DISABLE_PIP_VERSION_CHECK=1

COPY requirements.txt .
# 先装 CPU 版 torch，避免 sentence-transformers 拉上一整套 CUDA。
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["python", "main.py"]
