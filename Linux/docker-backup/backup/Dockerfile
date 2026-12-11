FROM alpine:3.20

# bash (scripts), postgresql16-client (pg_dump/pg_restore, must match the server's major version),
# tzdata (cron in your timezone), curl (optional webhook alerts)
RUN apk add --no-cache bash tzdata curl postgresql16-client

COPY *.sh /opt/backup/
RUN chmod +x /opt/backup/*.sh
ENV PATH="/opt/backup:${PATH}"

ENTRYPOINT ["/opt/backup/entrypoint.sh"]
