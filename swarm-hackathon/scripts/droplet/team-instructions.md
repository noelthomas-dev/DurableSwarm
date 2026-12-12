# Space Race team stack: how to get in

All our services run on a droplet. Nothing is public: you reach them through an SSH tunnel, then open them on `localhost` in your browser. No logins anywhere.

- **Server:** `24.199.108.55`
- **User:** `root`

## 1. Save the key (one time)

**Mac / Linux:** paste this whole block into a terminal.

```bash
mkdir -p ~/.ssh && cat > ~/.ssh/swarm_droplet <<'EOF'
[private key removed from the repository copy]
EOF
chmod 600 ~/.ssh/swarm_droplet
```

**Windows:** save the key (from `-----BEGIN` to `-----END ... KEY-----`, inclusive) as `C:\Users\<you>\.ssh\swarm_droplet` in Notepad, with no `.txt` extension. Then run the commands below in PowerShell.

## 2. Open the tunnel (every time you want to look)

```bash
ssh -i ~/.ssh/swarm_droplet -N -L 8400:localhost:8400 -L 8201:localhost:8201 -L 8200:localhost:8200 -L 8301:localhost:8301 -L 8300:localhost:8300 -L 8100:localhost:8100 -L 8410:localhost:8410 root@24.199.108.55
```

Type `yes` if it asks about the host fingerprint. After that it prints nothing, which means it's working. Leave that terminal open; `Ctrl+C` closes the tunnel.

## 3. Open the hub

**http://localhost:8400** links to everything. Start with the [executive summary](http://localhost:8400/reports/index.html).

| What | Link |
|---|---|
| Hub, reports, game docs, podcast | http://localhost:8400 |
| Mission Control (live telemetry) | http://localhost:8201 |
| Agent Ops (cards, plan approvals) | http://localhost:8301 |
| Mock match server API (Swagger) | http://localhost:8100/swagger |
| Team controller status | http://localhost:8410/v1/status |

## Just SSH in

```bash
ssh -i ~/.ssh/swarm_droplet root@24.199.108.55
```

The stack lives in `~/swarm-hackathon`. Handy once you're in:

```bash
cd ~/swarm-hackathon
docker compose ps                    # what's running
docker compose logs -f agent-ops     # follow one service's logs
```

## Troubleshooting

- **`bind: Address already in use`**: something on your laptop already uses that port. Remove that `-L` from the command (you lose that one service) or stop whatever is using it locally.
- **`Permission denied (publickey)`**: check the user is `root` and the key path is right. On Mac/Linux run `chmod 600 ~/.ssh/swarm_droplet`.
- **`UNPROTECTED PRIVATE KEY FILE`**: `chmod 600 ~/.ssh/swarm_droplet`.
- **It asks for 2FA, a password or a browser login**: that prompt is not from our server; the droplet only takes the key. Something on your machine is routing SSH (a work laptop's SSH config, a corporate proxy, a VPN). Bypass your SSH config:

  ```bash
  ssh -F /dev/null -o IdentitiesOnly=yes -i ~/.ssh/swarm_droplet root@24.199.108.55
  ```

  Add the same `-F /dev/null -o IdentitiesOnly=yes` to the tunnel command. On Windows use `-F NUL`. Still stuck: run it with `-v` and paste the output in chat.

## Notes

- This is a **practice world** (mock server), not the real match. Click around freely; nothing here touches the real game.
- Agent Ops runs on a mock model provider, so its cards are canned, not real model output.
- You have root on the box. Say so in chat before restarting or deleting containers.
