FROM python:3.12-slim

WORKDIR /projeto
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
WORKDIR /projeto/app

# Mostra os logs na hora, sem atraso
ENV PYTHONUNBUFFERED=1
