# Use python slim image which works great on ARM64
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies if needed (e.g. for building c-extensions)
RUN apt-get update && apt-get install -y gcc

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# We don't set a CMD here because we have two different services