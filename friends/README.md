# Open Maker for a few friends

Everybody gets an Open Maker of their own, on your computer, behind a sign-in. It runs on Linux and needs `bwrap`, `socat`, `systemd` and Python with `PyJWT` and `cryptography`.

```
browser ── Cloudflare Access ── cloudflared ── door.py ──┬── Sam's box: one Open Maker, no network ── desk ──┐
           who is it?           calls out,    checks the └── Alex's box ──────────────────────────── desk ──┴── Anthropic
           a code by email      no open port  signature                                     the key, and the limits
```

- **`door.py`** believes only what Cloudflare signed, for this application and for now. Then the address has to be on your own list, too.
- **`rooms.py`** gives each person a locked box: their designs, the program to read, and no network. It wakes in about two seconds and sleeps after twenty minutes.
- **`desk.py`** holds the shared key. No box ever has it. It counts what each answer costs, in cents, and stops at a limit for each person and one for all. A person may enter a key of their own instead, and that one isn't counted.
- The page has another name and logo, because [ours aren't part of the licence](../TRADEMARKS.md). `build.sh "The Workshop"` builds it.

You can look at your friends' designs, because they lie on your computer. The page tells them so.

## Try it without anybody else

`python3 try_it.py HOME PROGRAM sam@example.org` stands in for Cloudflare on this computer. Take a HOME that you don't use for friends.

## Put it online

It lies in one folder: `program/read` and `program/shared` with an installed Open Maker, `door/` with these files and the built page, and `home/` with your settings, the list and everybody's designs.

1. **A domain at Cloudflare.** In [Zero Trust](https://one.dash.cloudflare.com), choose a team name. The free plan is for up to 50 people.
2. **The application.** Access → Applications → a self-hosted one, for `cad.your-domain.com`. Its policy: *Allow*, *Emails*, and the address of each friend. As a way to sign in, *One-time PIN*. Note its *Application Audience (AUD) Tag*. Make this before the tunnel leads anywhere.
3. **The tunnel.** Networks → Tunnels → a new one, Cloudflared. Copy its token. Its public hostname is the same `cad.your-domain.com`, and leads to `HTTP` `127.0.0.1:8780`.
4. **`cloudflared`** on this computer, from [Cloudflare's own packages](https://pkg.cloudflare.com), or the program itself in `bin/`.
5. **A key for friends only**, in a workspace of its own with a spending limit, in [Anthropic's Console](https://platform.claude.com).

```sh
door/friends.sh setup https://cad.your-domain.com https://your-team.cloudflareaccess.com THE-AUD-TAG
door/friends.sh key        # asks for it, and doesn't show it
door/friends.sh token
door/friends.sh people add sam@example.org Sam --limit 10
door/friends.sh online
```

A new friend goes on both lists: the one at Cloudflare and `friends.sh people add`. `people remove` counts at once. `friends.sh offline` takes everything off the internet.

`source` has to lead to the source code of exactly what runs, because the AGPL asks for that as soon as others use a changed version. It stands in `door/source.txt`, or in `home/friends.json`. Without it the door doesn't open online.

What else can stand in `home/friends.json`, such as the limits, how many are awake at once and how much space each one has, is at the top of `people.py`.

## What it doesn't do

Agents from outside, plugins with programs, folders and a model of your own are only in an Open Maker on one's own computer. Prices are written in `desk.py`: a new model is offered once somebody writes its price there. If somebody presses Stop, what it cost is estimated.
