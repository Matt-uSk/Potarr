<p align="center">
  <img src="assets/banner.svg" alt="potarr" width="600">
</p>

<p align="center">
  <b>Share your Radarr &amp; Sonarr libraries with your friends — over private BitTorrent, straight into their *arr.</b>
</p>

<p align="center">
  <a href="https://github.com/Matt-uSk/Potarr/releases/latest"><img src="https://img.shields.io/github/v/release/Matt-uSk/Potarr?label=Release&color=2ea44f" alt="Release"></a>
  <a href="https://github.com/Matt-uSk/Potarr/stargazers"><img src="https://img.shields.io/github/stars/Matt-uSk/Potarr?label=Stars&color=f5a623&logo=github&logoColor=white" alt="Stars"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white" alt="Docker"></a>
  <a href="#translations"><img src="https://img.shields.io/badge/i18n-EN%20%C2%B7%20FR-4FB8A5" alt="Languages"></a>
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/Changelog-view-6f42c1" alt="Changelog"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-0075ca" alt="MIT"></a>
  <a href="https://ko-fi.com/mattusk"><img src="https://img.shields.io/badge/Ko--fi-Buy%20me%20a%20coffee-FF5E5B?logo=ko-fi&logoColor=white" alt="Ko-fi"></a>
</p>

<p align="center">
  🇬🇧 English · <a href="README.fr.md">🇫🇷 Français</a>
</p>

<p align="center">
  <img src="assets/screenshot-agent.jpg" alt="potarr agent dashboard" width="800">
</p>

---

> [!IMPORTANT]
> This project was built primarily using **AI-assisted development** (vibe-coded with Claude by Anthropic). It is a personal homelab tool for a small group of friends, not a product.

> [!WARNING]
> **No formal security audit** has been conducted. The server has to be reachable from the Internet: put it behind a reverse proxy with HTTPS. The agents must stay on each member's local network.

> [!CAUTION]
> Provided **as-is**, no warranty, no support. Use at your own risk and responsibility, and only share what you are allowed to share.

---

## How it works

potarr has two parts:

| | Where | Role |
|---|---|---|
| **Server** | one, at the group's host | accounts and single-use invite codes, shared catalogue with TMDB posters, private BitTorrent tracker, **one Torznab indexer** for everybody, web site |
| **Agent** | at each member's, next to Radarr, Sonarr and qBittorrent | reads Radarr/Sonarr, prepares the torrents, seeds on demand through the member's own qBittorrent, runs “Add to Radarr / Sonarr” |

Each member adds potarr as a Torznab indexer in Radarr and Sonarr. Releases shared by the other members then show up next to their usual trackers and download with their usual qBittorrent — **from every member who has them at once**.

- **Nothing to do once set up**: Radarr and Sonarr feed the catalogue, the agent does the rest.
- **Original release names** (before Radarr/Sonarr renamed the files) are published, so other members' *arr parse them properly and cross-seed recognises them.
- **Nothing is pushed into anyone's qBittorrent**: a file is only seeded when someone asks for it, then removed after a few idle days. **Files are never moved or deleted.**
- **No hashing when it can be avoided**: files still in a qBittorrent torrent (including **season packs**, found through hardlinks) reuse its piece hashes; only the rest is hashed, in the background, with a speed limit.
- **Agents only make outgoing connections**: only the server needs to be reachable from the Internet.

## Features

- Guided setup wizards (server and agent); the invite code is only spent once Radarr/Sonarr and qBittorrent have been checked
- Catalogue with posters, TMDB ratings, cast, trailers, sorting, filters (type, quality, member, “hide what I have”, “ready only”), accent-insensitive search, pagination, “Recently added” strip
- Series grouped by season, collapsible; season packs shown under their original name
- **Download one specific release** from a member, then imported by Radarr / Sonarr
- **Add to Radarr / Sonarr** from any details page (whole title or one season), optionally **through Seerr** (Overseerr / Jellyseerr)
- What a friend searches for is prepared first on the members who have it
- **qBittorrent port test** from the internet, to spot a member the others cannot reach
- **Notifications** per member to Discord, ntfy or a JSON webhook (agent offline, missing folder, closed port, finished download)
- qBittorrent 4.5+ and 5.x (password or API key), Radarr v3+, Sonarr v3/v4
- Light, dark and **OLED black** themes · English and French, [more welcome](#translations)
- Docker images for `amd64` and `arm64`

## Quick start

### Member: install the agent

The media volume **must be mounted at the same path as in Radarr/Sonarr** (read-only is enough):

```yaml
services:
  potarr-agent:
    image: ghcr.io/matt-usk/potarr-agent:latest
    container_name: potarr-agent
    restart: unless-stopped
    ports:
      - "7677:7677"
    environment:
      - TZ=Europe/Zurich
    volumes:
      - ./config:/config
      - /volume1/data:/data:ro   # same as in your Radarr, with :ro
```

```bash
mkdir config && docker compose up -d
# → http://<your-ip>:7677, the wizard guides you
```

On Synology, create the `config` folder first (Container Manager doesn't). Then add the Torznab URL and key shown at the end of the wizard to Radarr and Sonarr (Settings → Indexers → + → Torznab). Keep **Minimum Seeders at 1** (the default): a release whose owners are all offline is announced with 0 seeders, so Radarr and Sonarr pick another one instead of getting stuck.

Full guide: [agent/README.md](agent/README.md) (French).

### Host: install the server

```yaml
services:
  potarr-server:
    image: ghcr.io/matt-usk/potarr-server:latest
    container_name: potarr-server
    restart: unless-stopped
    ports:
      - "7676:7676"
    environment:
      - TZ=Europe/Zurich
      - TRUSTED_PROXIES=1   # only behind a reverse proxy
    volumes:
      - ./config:/config
```

Open port 7676 once, create the admin account, set the public HTTPS address and (optionally) a TMDB key, then create invite codes in **Admin**. The host shares their own library by installing an agent too and leaving the invite code empty.

**Updates**: the interface tells you when a new version is out (it asks GitHub, every 6 hours at most). To turn this off, add `UPDATE_CHECK=0` to `environment`.

Full guide: [server/README.md](server/README.md) (French).

### Update

```bash
docker compose pull && docker compose up -d
```

or let Watchtower / Dockhand do it. `config/` is kept; the database migrates itself. The running version is shown next to the logo.

## Translations

The UI is French at the source; every other language is a plain JSON file next to the code:

```
server/locales/en.json
agent/locales/en.json
```

Keys are the French sentences, values their translation; `{n}`, `{app}`… are placeholders to keep as is. To add a language:

1. copy `en.json` to `<code>.json` (e.g. `de.json`) in **both** `server/locales/` and `agent/locales/`, and set `_meta.label` (e.g. `"Deutsch"`);
2. translate the values — an empty value falls back to French;
3. try it without rebuilding: drop the file into `config/locales/` of your server or agent, it appears in the language picker;
4. `python3 tools/i18n.py check` lists what is missing; open a pull request.

Each user picks their language in **My account** (server) or **Settings** (agent); by default the browser language is used.

## Security

| Data | Protection |
|------|------------|
| Passwords | Werkzeug hash |
| Two-factor authentication (optional, server and agent) | TOTP, encrypted secret (Fernet), hashed recovery codes, each code works once |
| Passkeys (optional, server) | WebAuthn, biometrics or PIN required, bound to the public HTTPS address; only the public key is stored |
| API keys (Radarr, Sonarr, qBittorrent, Seerr, TMDB), agent token | Fernet encryption, key in `config/.secret` (or `SECRET_KEY`) |
| Agent tokens on the server | stored hashed (SHA-256) |
| Torrents | `private=1` + `source=potarr`: a separate swarm, no DHT/PEX, never mixed with an existing private tracker |

**Lost phone and recovery codes?** A member asks the admin (Administration → Members → Remove 2FA). The admin runs `docker exec potarr-server python -m app.reset_2fa <username>`. For an agent: `docker exec potarr-agent python -m app.reset_2fa && docker restart potarr-agent`.

Setup endpoints lock after the first configuration. Suspending a member cuts their indexer, tracker access and jobs immediately.

## Changelog

See [CHANGELOG.md](CHANGELOG.md).

## Support the project

potarr is free. If it helps you, you can buy me a coffee on **[Ko-fi](https://ko-fi.com/mattusk)** ☕ — thanks!

## License

MIT
