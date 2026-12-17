
FROM python:3.13.11-slim-trixie@sha256:2b9c9803c6a287cafa0a8c917211dddd23dcd2016f049690ee5219f5d3f1636e
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/portal
COPY media-manager/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ARG HLS_VERSION=1.7.4
ARG HLS_SHA512=3GlxGdPvT2YHvQYOt+yOzT/DEior/qJVNIylHA77kgeoBTdQQqi70GwefNEUmHQeNGyjC8U62+bruqW/Tpm+tg==
RUN mkdir -p static \
    && python -c 'import base64, hashlib, io, sys, tarfile, urllib.request; version, digest=sys.argv[1:]; data=urllib.request.urlopen(f"https://registry.npmjs.org/hls.js/-/hls.js-{version}.tgz", timeout=45).read(); assert base64.b64encode(hashlib.sha512(data).digest()).decode() == digest; archive=tarfile.open(fileobj=io.BytesIO(data)); open("static/hls.min.js", "wb").write(archive.extractfile("package/dist/hls.min.js").read()); open("static/hls.LICENSE", "wb").write(archive.extractfile("package/LICENSE").read())' "$HLS_VERSION" "$HLS_SHA512"
COPY portal/ .
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers", "--no-access-log", "--no-server-header"]
