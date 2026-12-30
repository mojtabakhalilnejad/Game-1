#!/usr/bin/env bash
# Makes the fixed key that signs mock test APKs, and nothing else
# (docs/mock-signing.md). The owner runs it once, on their own computer or in a
# browser shell. Needs bash and openssl.
#
# Usage: make_mock_key.sh [NEW_FOLDER]     (default: ~/mock-signing-key)
#
# NEW_FOLDER must not exist and must not be inside a git checkout. It gets
# mock.p12, keystore.base64, keystore.password and certificate.sha256, readable
# by you alone. No secret is printed. NOT for release signing.
set +x
set -euo pipefail
umask 077

fail() { echo "make_mock_key: $*" >&2; exit 1; }

[ $# -le 1 ] || fail "give at most one folder"
target=${1:-${HOME:?}/mock-signing-key}
command -v openssl >/dev/null || fail "openssl is not installed"
[ ! -e "$target" ] && [ ! -L "$target" ] || fail "$target exists already; choose a new folder"
parent=$(cd -P -- "$(dirname -- "$target")" 2>/dev/null && pwd -P) ||
  fail "the folder above $target does not exist"
folder=$parent/$(basename -- "$target")
# A key inside a checkout is one `git add` away from being published.
up=$parent
while :; do
  [ ! -e "$up/.git" ] || fail "$folder is inside the git checkout $up; choose a folder outside it"
  [ "$up" != / ] || break
  up=$(dirname -- "$up")
done

mkdir -m 700 -- "$folder" || fail "cannot create $folder"
done_well=
cleanup() {
  rm -f -- "$folder/key.pem" "$folder/certificate.pem"
  if [ -z "$done_well" ]; then
    rm -f -- "$folder/mock.p12" "$folder/keystore.base64" \
      "$folder/keystore.password" "$folder/certificate.sha256"
    rmdir -- "$folder" 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

password=$(openssl rand -hex 32)
[ ${#password} -eq 64 ] || fail "openssl gave no random password"
printf '%s' "$password" >"$folder/keystore.password"
# The password goes to openssl in its environment, never on a command line.
export MOCK_KEY_PASSWORD=$password

# 30 years. The name says what the key is for and holds nothing personal.
openssl req -x509 -newkey rsa:3072 -sha256 -days 10958 \
  -subj "/CN=mock test only - not for release" \
  -keyout "$folder/key.pem" -passout env:MOCK_KEY_PASSWORD \
  -out "$folder/certificate.pem" 2>/dev/null || fail "openssl could not make the key"
# PKCS12 as Java 11 and newer read it: AES-256 and SHA-256.
openssl pkcs12 -export -name mock \
  -inkey "$folder/key.pem" -passin env:MOCK_KEY_PASSWORD \
  -in "$folder/certificate.pem" \
  -keypbe AES-256-CBC -certpbe AES-256-CBC -macalg sha256 \
  -passout env:MOCK_KEY_PASSWORD -out "$folder/mock.p12" ||
  fail "openssl could not write the keystore"
unset MOCK_KEY_PASSWORD password

openssl base64 -A -in "$folder/mock.p12" -out "$folder/keystore.base64"
# Lower case, no colons: the form apksigner prints and CI compares.
fingerprint=$(openssl x509 -in "$folder/certificate.pem" -outform DER |
  openssl dgst -sha256 -r)
fingerprint=${fingerprint%% *}
[ ${#fingerprint} -eq 64 ] || fail "no certificate fingerprint"
printf '%s\n' "$fingerprint" >"$folder/certificate.sha256"
done_well=1

cat <<END
Made in $folder (keep it private, never commit or send it):

  keystore.base64     the secret MOCK_KEYSTORE_BASE64
  keystore.password   the secret MOCK_KEYSTORE_PASSWORD
  mock.p12            the keystore itself
  certificate.sha256  not a secret

The repository variable MOCK_CERT_SHA256 is:

  $fingerprint

Next: follow docs/mock-signing.md, "One-time setup". Then keep a private offline
copy of mock.p12 and keystore.password, and delete keystore.base64.
END
