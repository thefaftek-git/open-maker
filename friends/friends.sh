#!/bin/bash
# The Open Maker for friends, on this computer. See README.md.
#   friends.sh setup ORIGIN TEAM AUD   https://cad.example.com https://my-team.cloudflareaccess.com 64-letters
#   friends.sh key | token             asks for the shared Anthropic key, or for the token of the Cloudflare Tunnel. Neither is shown
#   friends.sh start | stop | status | log
#   friends.sh online | offline        connects the tunnel, now and after each restart of this computer, or takes it away again
#   friends.sh people …                list | add EMAIL NAME [--limit DOLLARS] | limit NAME DOLLARS | remove NAME
set -euo pipefail; umask 077
F=$(cd "$(dirname "$0")/.." && pwd); H=$F/home; U=$HOME/.config/systemd/user; DOOR=open-maker-friends.service; TUNNEL=open-maker-friends-tunnel.service
die() { echo "$*" >&2; exit 1; }
secret() { # NAME PREFIX WHAT: typed without being shown, and kept in a file that only this user can read
  local said; read -rsp "$3: " said; echo; said=$(tr -d '[:space:]' <<< "$said"); [[ $said == $2* && ${#said} -gt 30 ]] || die "That doesn't look right. Nothing was changed."
  printf %s "$said" > "$H/.$1.new"; mv "$H/.$1.new" "$H/$1"; echo "Kept in $H/$1."
}
cloudflared() { command -v cloudflared || { [ -x "$F/bin/cloudflared" ] && echo "$F/bin/cloudflared"; } || die "cloudflared isn't installed. See README.md."; }
units() {
  mkdir -p "$U"
  cat > "$U/$DOOR" <<END
[Unit]
Description=Open Maker for friends: the door
[Service]
ExecStart=/usr/bin/python3 -I -B $F/door/door.py $H $F/program
Restart=on-failure
RestartSec=5
MemoryMax=2G
[Install]
WantedBy=default.target
END
  cat > "$U/$TUNNEL" <<END
[Unit]
Description=Open Maker for friends: the Cloudflare Tunnel
After=$DOOR
Wants=$DOOR
[Service]
ExecStart=$(cloudflared 2>/dev/null || echo /bin/false) tunnel --no-autoupdate run --token-file $H/tunnel-token
Restart=always
RestartSec=10
MemoryMax=500M
[Install]
WantedBy=default.target
END
  systemctl --user daemon-reload
}
opens() { # until the door answers. Without a signature it has to say no
  local port; port=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("port", 8780))' "$H/friends.json")
  for _ in $(seq 40); do [ "$(curl -s -o /dev/null -m 2 -w '%{http_code}' "http://127.0.0.1:$port/")" = 421 ] && { echo "The door is open on this computer, port $port. Nobody gets in without Cloudflare's signature."; return; }; sleep 0.25; done
  journalctl --user -u $DOOR -n 5 --no-pager -o cat >&2; die "The door did not open."
}
mkdir -p "$H"
case "${1:-status}" in
  setup) [ $# = 4 ] || die "friends.sh setup ORIGIN TEAM AUD"
    python3 -c 'import json,os,sys
file, origin, team, aud = sys.argv[1:]; said = json.load(open(file)) if os.path.exists(file) else {}
said |= {"origin": origin.rstrip("/"), "team": team.rstrip("/"), "aud": aud}; json.dump(said, open(file, "w"), indent=1)' "$H/friends.json" "$2" "$3" "$4"
    python3 -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import people, pathlib
try: people.settings(pathlib.Path(sys.argv[2])); print("The settings are fine.")
except people.Wrong as exc: raise SystemExit(str(exc))' "$F/door" "$H" ;;
  key) secret key sk-ant- "The Anthropic key for friends" ;;
  token) secret tunnel-token ey "The token of the tunnel" ;;
  start) [ -s "$H/friends.json" ] || die "First: friends.sh setup"; [ -s "$H/key" ] || echo "There is no shared key yet, so only people with a key of their own can design: friends.sh key"
    units; systemctl --user restart $DOOR; opens ;;
  stop) systemctl --user stop $TUNNEL $DOOR 2>/dev/null || true; echo "Stopped." ;;
  online) [ -s "$H/tunnel-token" ] || die "First: friends.sh token"; cloudflared > /dev/null; "$0" start
    systemctl --user enable -q $DOOR $TUNNEL; systemctl --user restart $TUNNEL; sleep 4; systemctl --user is-active -q $TUNNEL || die "The tunnel did not connect: journalctl --user -u $TUNNEL"
    echo "Online. It comes back by itself after a restart of this computer." ;;
  offline) systemctl --user disable -q --now $TUNNEL 2>/dev/null || true; systemctl --user disable -q $DOOR 2>/dev/null || true; echo "Nobody can reach it from outside any more. The door itself: friends.sh stop" ;;
  status) for one in $DOOR $TUNNEL; do echo "$one $(systemctl --user is-active $one || true)"; done; systemctl --user list-units --no-legend 'open-maker-friend-*' | awk '{print "awake: " $1}'
    [ -s "$H/people.json" ] && python3 -B "$F/door/people.py" "$H" list || echo "Nobody is on the list yet." ;;
  log) journalctl --user -u $DOOR -u $TUNNEL -n "${2:-30}" --no-pager -o short-iso ;;
  people) shift; python3 -B "$F/door/people.py" "$H" "$@" ;;
  *) sed -n '2,9p' "$0"; exit 1 ;;
esac
