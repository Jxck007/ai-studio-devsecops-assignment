# syntax=docker/dockerfile:1
FROM python:3.12-slim
# Optional: trust a corporate/egress proxy CA during the build only (never baked into the image).
RUN --mount=type=secret,id=pip_ca,required=false \
    if [ -f /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    pip install --no-cache-dir prometheus-client==0.21.1
COPY probe.py /srv/probe.py
CMD ["python", "/srv/probe.py"]
