#!/usr/bin/env bash
# Generate an encrypted RSA 2048 key pair for Snowflake key-pair auth (SNOWFLAKE_JWT).
# Usage: SNOWFLAKE_PRIVATE_KEY_PASSPHRASE=... scripts/gen-keypair.sh [name]
# Writes .secrets/<name>.p8 (private, PKCS#8, AES-256) and .secrets/<name>.pub; never overwrites.
set -euo pipefail

name="${1:-snowflake}"
dir=".secrets"
private="$dir/$name.p8"
public="$dir/$name.pub"

: "${SNOWFLAKE_PRIVATE_KEY_PASSPHRASE:?set SNOWFLAKE_PRIVATE_KEY_PASSPHRASE first}"
if [[ -e "$private" ]]; then
  echo "$private already exists; refusing to overwrite" >&2
  exit 1
fi

mkdir -p "$dir"
umask 077
openssl genrsa 2048 2>/dev/null \
  | openssl pkcs8 -topk8 -v2 aes-256-cbc -inform PEM -out "$private" -passout env:SNOWFLAKE_PRIVATE_KEY_PASSPHRASE
openssl rsa -in "$private" -passin env:SNOWFLAKE_PRIVATE_KEY_PASSPHRASE -pubout -out "$public" 2>/dev/null

echo "private key: $private"
echo "public key:  $public"
echo "Register it in Snowsight: ALTER USER <user> SET RSA_PUBLIC_KEY='<body of $public without the BEGIN/END lines>';"
