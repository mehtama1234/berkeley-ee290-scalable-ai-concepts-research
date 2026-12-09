# syntax=docker/dockerfile:1
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# Keep APT on the dated snapshot recorded in this immutable base image.
ARG DEBIAN_SNAPSHOT=20261123T000000Z

COPY app/backend/requirements.lock /tmp/requirements.lock
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN --mount=type=secret,id=proxy-ca,target=/tmp/session-proxy-ca.crt,required=false \
    set -eu; \
    if [ -s /tmp/session-proxy-ca.crt ]; then \
        install -m 0644 /tmp/session-proxy-ca.crt /usr/local/share/ca-certificates/aetherstack-session-proxy.crt; \
        update-ca-certificates; \
    fi; \
    sed -i \
        -e "s#http://deb.debian.org/debian-security#http://snapshot.debian.org/archive/debian-security/${DEBIAN_SNAPSHOT}#" \
        -e "s#http://deb.debian.org/debian#http://snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT}#" \
        /etc/apt/sources.list.d/debian.sources; \
    printf '%s\n' 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99snapshot; \
    apt-get update; \
    apt-get install --no-install-recommends -y git=1:2.47.3-0+deb13u1; \
    rm -rf /var/lib/apt/lists/*; \
    PIP_CERT=/etc/ssl/certs/ca-certificates.crt pip install --no-cache-dir --require-hashes -r /tmp/requirements.lock; \
    rm /tmp/requirements.lock; \
    if [ -f /usr/local/share/ca-certificates/aetherstack-session-proxy.crt ]; then \
        rm /usr/local/share/ca-certificates/aetherstack-session-proxy.crt; \
        update-ca-certificates --fresh; \
    fi

WORKDIR /workspace
