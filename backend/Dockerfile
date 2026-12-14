FROM python:3.12-slim AS whisper-builder
RUN apt-get update && apt-get install -y --no-install-recommends git cmake build-essential ca-certificates && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch v1.7.6 https://github.com/ggml-org/whisper.cpp.git /src/whisper && cmake -S /src/whisper -B /src/whisper/build -DBUILD_SHARED_LIBS=OFF -DGGML_NATIVE=OFF -DWHISPER_BUILD_TESTS=OFF && cmake --build /src/whisper/build --target whisper-cli --config Release -j2

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng tesseract-ocr-ara ffmpeg libgomp1 curl && rm -rf /var/lib/apt/lists/* && useradd --create-home --uid 10001 inbox
WORKDIR /srv/backend
COPY pyproject.toml requirements.lock ./
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.lock
COPY . .
RUN pip install --no-cache-dir --no-deps . && chown -R inbox:inbox /srv/backend
COPY --from=whisper-builder /src/whisper/build/bin/whisper-cli /opt/whisper/bin/whisper-cli
USER inbox
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
