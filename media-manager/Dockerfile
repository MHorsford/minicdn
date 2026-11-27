FROM mwader/static-ffmpeg:8.0.1@sha256:252705ff88532fa338e7065c21792756552f8fe7c212f84bc503d3c340689594 AS transcode
FROM python:3.13.11-slim-trixie@sha256:2b9c9803c6a287cafa0a8c917211dddd23dcd2016f049690ee5219f5d3f1636e

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

COPY --from=transcode /ffmpeg /ffprobe /usr/local/bin/
COPY --from=transcode /versions.json /opt/ffmpeg/versions.json
RUN groupadd --gid 10001 media \
    && useradd --uid 10001 --gid media --no-create-home media \
    && install -d -m 0755 -o media -g media /media /media/public /media/public/videos \
    && install -d -m 0700 -o media -g media /state /state/uploads /media/staging

WORKDIR /opt/minicdn
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY templates ./templates
COPY static ./static
ARG HLS_VERSION=1.7.4
ARG HLS_SHA512=3GlxGdPvT2YHvQYOt+yOzT/DEior/qJVNIylHA77kgeoBTdQQqi70GwefNEUmHQeNGyjC8U62+bruqW/Tpm+tg==
RUN python -c 'import base64, hashlib, io, sys, tarfile, urllib.request; version, digest=sys.argv[1:]; data=urllib.request.urlopen(f"https://registry.npmjs.org/hls.js/-/hls.js-{version}.tgz", timeout=45).read(); assert base64.b64encode(hashlib.sha512(data).digest()).decode() == digest; archive=tarfile.open(fileobj=io.BytesIO(data)); open("static/hls.min.js", "wb").write(archive.extractfile("package/dist/hls.min.js").read()); open("static/hls.LICENSE", "wb").write(archive.extractfile("package/LICENSE").read())' "$HLS_VERSION" "$HLS_SHA512"

USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--limit-concurrency", "24", "--no-access-log"]
