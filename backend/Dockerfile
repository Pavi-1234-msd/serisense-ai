FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip check
COPY *.py ./
COPY firebase/*.py firebase/
COPY middleware/*.py middleware/
COPY models/*.py models/
COPY routes/*.py routes/
COPY services/*.py services/
COPY knowledge_base/*.json knowledge_base/
COPY model/mulberry_model.tflite model/
RUN python check_inference.py
RUN useradd --create-home api && chown api:api /app
USER api
CMD ["gunicorn", "-c", "gunicorn.conf.py", "app:app"]
