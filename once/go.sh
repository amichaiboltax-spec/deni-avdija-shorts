set -eu
[ "${GITHUB_RUN_ATTEMPT}" = 1 ] || { echo "RESULT already ran, not uploading twice"; exit 1; }
echo "d0d913e4585aa0b5f13f53079e87b90a0d7bc711c944f2bff48fa9e7d87cbb82  once/avdija_celtics_new.mp4" | sha256sum -c
python upload_youtube.py --video once/avdija_celtics_new.mp4 --meta once/short_new.json --thumbnail once/cover_new.jpg --privacy public | tee /tmp/log
ID=$(grep -o 'shorts/[A-Za-z0-9_-]*' /tmp/log | cut -d/ -f2); echo "RESULT id $ID"
for i in $(seq 8); do
  c=$(curl -s -o /tmp/o -w '%{http_code}' "https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v=$ID"); echo "RESULT oembed $c $(head -c 200 /tmp/o)"
  curl -sL -A "Mozilla/5.0" "https://www.youtube.com/watch?v=$ID" | grep -oE '"isUnlisted":[a-z]+|"isPrivate":[a-z]+|"playabilityStatus":\{"status":"[A-Z_]+"' | sort -u | sed 's/^/RESULT /'
  [ "$c" = 200 ] && break; sleep 15
done
