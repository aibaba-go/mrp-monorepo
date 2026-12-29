# Backup image (mrp-backup): the tools of the server's PostgreSQL version, and Alibaba Cloud's
# ossutil. Backs up (backup.sh), archives (wal-upload.sh) and restores (restore.sh). Build
# context: scripts/docker/.
FROM postgres:18
ARG OSSUTIL_VERSION=2.4.0
ARG OSSUTIL_SHA256=85edf66b2fb7238f5c7e25cab820cf29312319fe4935b7c86a6b8485eb434f3c
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl unzip; \
    curl -fsSL -o /tmp/ossutil.zip \
      "https://gosspublic.alicdn.com/ossutil/v2/${OSSUTIL_VERSION}/ossutil-${OSSUTIL_VERSION}-linux-amd64.zip"; \
    echo "${OSSUTIL_SHA256}  /tmp/ossutil.zip" | sha256sum -c -; \
    unzip -j /tmp/ossutil.zip "*/ossutil" -d /usr/local/bin; \
    chmod 755 /usr/local/bin/ossutil; \
    rm /tmp/ossutil.zip; \
    apt-get purge -y --auto-remove curl unzip; \
    rm -rf /var/lib/apt/lists/*
COPY --chmod=755 backup.sh wal-upload.sh restore.sh /usr/local/bin/
ENTRYPOINT ["backup.sh"]
