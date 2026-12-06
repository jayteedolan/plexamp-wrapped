# Security

plexamp-wrapped is a local command line tool. It never uploads anything: it only talks to the
Tautulli / Plex servers you point it at and writes files to your disk.

- Prefer environment variables or a config file (`chmod 600`) for API keys/tokens. Command line
  arguments are visible to other local users via `ps`.
- Database sources only read a temporary *copy* of the file, so your live Plex/Tautulli database is
  never opened or modified.
- Credentials are never written to the output folder or included in error messages.

To report a vulnerability, please open a private security advisory on the GitHub repository
(Security tab) rather than a public issue.
