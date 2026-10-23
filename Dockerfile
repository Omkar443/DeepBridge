FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
WORKDIR /srv/gateway
COPY pyproject.toml requirements.lock ./
COPY app ./app
# Browser revision comes from the pinned Python package, not an unrelated image tag.
RUN pip install --no-cache-dir -c requirements.lock . && python -m playwright install --with-deps chromium \
    && useradd --create-home --uid 1000 gateway \
    && mkdir -p .data/browser-profile .debug \
    && chown -R gateway:gateway /srv/gateway /opt/playwright
USER gateway
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"
CMD ["python", "-m", "app.cli", "serve"]
