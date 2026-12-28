# The log of the app has no IP addresses or positions (QR11).
set -eo pipefail
docker logs dryline 2>&1 | tee log.txt
! grep -v 'running on http://0.0.0.0:' log.txt | grep -E '([0-9]{1,3}\.){3}[0-9]{1,3}|[0-9]+\.[0-9]{2}'
