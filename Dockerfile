FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY trener ./trener
RUN useradd --uid 1000 trener && install -d -o trener /dane
USER trener
ENV TRENER_DANE=/dane PYTHONUNBUFFERED=1
VOLUME /dane
EXPOSE 8000
HEALTHCHECK --interval=1m --timeout=5s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/zdrowie', timeout=4)"]
CMD ["uvicorn", "trener.web:app", "--host", "0.0.0.0", "--port", "8000"]
