# Self-hosted Folio (e.g. a home server / Raspberry Pi 5). Build from the backend/ folder:
#   docker build -t folio .
#   docker run -d -p 8765:8765 -e FOLIO_TOKEN=change-me \
#     -v ~/folio-library:/data -v ~/folio-config:/config folio
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY folio ./folio
RUN pip install --no-cache-dir .
ENV FOLIO_LIBRARY=/data FOLIO_CONFIG=/config/config.json
EXPOSE 8765
CMD ["folio", "--host", "0.0.0.0", "--port", "8765"]
