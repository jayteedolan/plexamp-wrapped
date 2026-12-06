FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir . && useradd --create-home --uid 1000 wrapped && mkdir /data && chown wrapped /data

USER wrapped
WORKDIR /data
ENTRYPOINT ["plexamp-wrapped"]
CMD ["--help"]
