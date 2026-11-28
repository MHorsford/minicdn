FROM python:3.13.11-slim-trixie@sha256:2b9c9803c6a287cafa0a8c917211dddd23dcd2016f049690ee5219f5d3f1636e
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/generator
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip check \
    && install -d -m 0700 -o 10001 -g 10001 /results
COPY loadgen/ ./loadgen/
COPY scenarios/ ./scenarios/
USER 10001:10001
CMD ["python", "-m", "loadgen", "serve"]
