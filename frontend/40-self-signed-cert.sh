#!/bin/sh
# Yerel kurulum için öz imzalı sertifika üretir (yalnızca sertifika yoksa).
# Pilot sunucusunda bu klasöre Let's Encrypt sertifikası bağlanır (A-7); betik onu ezmez.
set -eu
CERT_DIR=/etc/nginx/certs
if [ ! -s "$CERT_DIR/fullchain.pem" ] || [ ! -s "$CERT_DIR/privkey.pem" ]; then
  mkdir -p "$CERT_DIR"
  openssl req -x509 -nodes -newkey rsa:2048 -days 365 \
    -subj "/CN=${SERVER_NAME:-localhost}" \
    -addext "subjectAltName=DNS:${SERVER_NAME:-localhost},DNS:localhost,IP:127.0.0.1" \
    -keyout "$CERT_DIR/privkey.pem" -out "$CERT_DIR/fullchain.pem"
  echo "Öz imzalı sertifika üretildi: $CERT_DIR (CN=${SERVER_NAME:-localhost})"
fi
