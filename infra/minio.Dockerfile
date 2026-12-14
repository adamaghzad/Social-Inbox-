# MinIO Community Docker Hub images were removed. Build the specified OSS release from upstream source.
FROM golang:1.25-alpine AS build
RUN apk add --no-cache git
RUN git clone --depth 1 --branch RELEASE.2025-10-15T17-29-55Z https://github.com/minio/minio.git /src
WORKDIR /src
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/minio .

FROM alpine:3.22
RUN apk add --no-cache ca-certificates curl && addgroup -g 10001 inbox && adduser -D -u 10001 -G inbox inbox && mkdir /data && chown inbox:inbox /data
COPY --from=build /out/minio /usr/local/bin/minio
USER inbox
EXPOSE 9000
ENTRYPOINT ["minio"]
