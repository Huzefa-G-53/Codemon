FROM python:3.11-slim

RUN apt-get update && \
    apt-get install -y --no-install-recommends gcc libc6-dev coreutils && \
    rm -rf /var/lib/apt/lists/*

RUN groupadd -g 1000 runner && \
    useradd -u 1000 -g 1000 -m -s /bin/sh runner && \
    mkdir -p /workspace && \
    chown -R 1000:1000 /workspace

WORKDIR /workspace
USER 1000:1000
