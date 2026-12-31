#!/bin/bash
# Runs inside a friend's box, which has no network: Open Maker, and one relay in each direction through a socket file
R=$1  # where the program lies in here
rm -f /me/run/om.sock
/usr/bin/socat UNIX-LISTEN:/me/run/om.sock,fork,mode=600 TCP:127.0.0.1:8765 &
/usr/bin/socat TCP-LISTEN:8099,bind=127.0.0.1,fork,reuseaddr UNIX-CONNECT:/desk/ai.sock &
exec "$R/read/.venv/bin/python" -m open_maker --port 8765 --no-browser --ready-json --designs /me/designs --settings /me/settings > /dev/null
