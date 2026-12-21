#!/bin/sh
# Monte le banc complet : qBittorrent de Bobby, faux Radarr/Sonarr/Seerr, serveur potarr (7676), agent (7677).
set -e
T=$(cd "$(dirname "$0")" && pwd); A=$(dirname "$T"); S=${SERVER_DIR:-$(dirname "$A")/server}
pkill -f qbittorrent-nox || true; pkill -f fake_arr.py || true; pkill -f fake_seerr.py || true
pkill -f "from app import create_app" || true; sleep 1
python3 "$T/setup_bench.py" > /dev/null
rm -rf /tmp/pcfg-bench
qbittorrent-nox --profile=/tmp/pa/qbt > /tmp/pa/qbt.log 2>&1 &
python3 "$T/fake_arr.py" radarr 7878 /tmp/pa/radarr.json > /tmp/pa/radarr.log 2>&1 &
python3 "$T/fake_arr.py" sonarr 8989 /tmp/pa/sonarr.json > /tmp/pa/sonarr.log 2>&1 &
python3 "$T/fake_seerr.py" 5055 > /tmp/pa/seerr.log 2>&1 &
(cd "$S" && DATA_DIR=/tmp/pcfg-bench WAN_AUTODETECT=0 nohup python3 -c "from app import create_app; create_app().run(host='127.0.0.1', port=7676, threaded=True)" > /tmp/pa/server.log 2>&1 &)
(cd "$A" && DATA_DIR=/tmp/pa/config nohup python3 -c "from app import create_app; create_app().run(host='127.0.0.1', port=7677, threaded=True)" > /tmp/pa/agent.log 2>&1 &)
sleep 4
python3 - <<'PY'
import requests, time
Q = "http://127.0.0.1:8181/api/v2"
s = requests.Session(); s.headers["Referer"] = "http://127.0.0.1:8181"
for _ in range(20):
    try:
        if s.post(f"{Q}/auth/login", data={"username": "admin", "password": "qbit-pass-bob"}).text == "Ok.": break
    except requests.RequestException: pass
    time.sleep(0.5)
s.post(f"{Q}/app/setPreferences", data={"json": '{"max_ratio_enabled": true, "max_ratio": 1, "max_ratio_act": 3}'})
for f, path, cat in (("/tmp/pa/arrival-origine.torrent", "/tmp/pa/data/torrents/films", "radarr"),
                     ("/tmp/pa/severance-pack.torrent", "/tmp/pa/data/torrents/series", "tv-sonarr")):
    s.post(f"{Q}/torrents/add", files={"torrents": open(f, "rb")},
           data={"savepath": path, "category": cat, "skip_checking": "true", "autoTMM": "false"})
time.sleep(3)
for t in s.get(f"{Q}/torrents/info").json():
    print(" qBit :", t["name"], t["state"], t["progress"], t["hash"])
PY
