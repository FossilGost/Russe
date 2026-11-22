FROM caddy:2-alpine AS proxy
COPY Caddyfile /etc/caddy/Caddyfile

FROM python:3.12-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SLOVO_DATA_DIR=/data HOST=0.0.0.0 PORT=8080
WORKDIR /app
COPY requirements.txt .
COPY requirements.lock .
RUN pip install --no-cache-dir --upgrade "pip>=26.2" \
    && pip install --no-cache-dir -r requirements.txt -c requirements.lock \
    && useradd --uid 10001 --create-home slovo \
    && install -d -m 0700 -o slovo -g slovo /data /backups
COPY app.py accounts.py storage.py security.py speech.py serve.py wsgi.py ./
COPY data/*.json data/alphabet.py data/appearance.py data/book_lessons.py data/calendar_numbers.py data/courses.py data/learning.py data/
COPY data/book_lessons/ data/book_lessons/
COPY data/book_pages/ data/book_pages/
COPY templates/ templates/
COPY static/ static/
COPY scripts/ scripts/
USER slovo
EXPOSE 8080
CMD ["python", "serve.py"]
