ARG BASE_IMAGE
FROM ${BASE_IMAGE}
COPY requirements.txt /opt/requirements.txt
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --only-binary=:all: --require-hashes -r /opt/requirements.txt \
    && /opt/venv/bin/pip check
ENV PATH=/opt/venv/bin:/usr/local/bin:/usr/bin:/bin
USER 65532:65532
WORKDIR /source
