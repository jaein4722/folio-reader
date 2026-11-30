# Self-hosted Snowlit (e.g. a home server / Raspberry Pi 5). Build from the backend/ folder:
#   docker build -t snowlit .
#   docker run -d -p 8765:8765 -e SNOWLIT_TOKEN=change-me \
#     -v ~/snowlit-library:/data -v ~/snowlit-config:/config snowlit
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY snowlit ./snowlit
RUN pip install --no-cache-dir .
ENV SNOWLIT_LIBRARY=/data SNOWLIT_CONFIG=/config/config.json
EXPOSE 8765
CMD ["snowlit", "--host", "0.0.0.0", "--port", "8765"]
