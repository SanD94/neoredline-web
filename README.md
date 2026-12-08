# Neoredline Web

Import Word manuscripts, read and edit chapters, download rebuilt documents, import collaborator reviews, and record journal submissions in a browser. The app runs the `neoredline` command and shares its per-user project registry. Open a manuscript to read its formatted chapters, then choose **Edit chapter** to add, change, or remove Markdown text. Saving updates the chapter files used by the next Word export. Commit your changes in the manuscript’s Git repository as you would with the CLI.

## Run from any directory

Install Git, Pandoc, and `uv`. Configure your Git author identity before importing a manuscript. From this checkout, install both commands on your user PATH:

```sh
uv tool install --reinstall ../neoredline
uv tool install --reinstall .
```

Run `neoredline-web` from any directory and open `http://127.0.0.1:8765/` on the same machine. Use `--port` to change the port or `--projects-dir` to change where the app imports new manuscripts. The default import location is `$XDG_DATA_HOME/neoredline/projects` (`~/.local/share/neoredline/projects` if unset). Existing registered projects can live anywhere.

## Run as a Linux user service

The service expects the commands in `~/.local/bin` and includes the standard Linux and Linuxbrew paths for Git and Pandoc. Install and start it from this checkout:

```sh
install -Dm644 neoredline-web.service ~/.config/systemd/user/neoredline-web.service
systemctl --user daemon-reload
systemctl --user enable --now neoredline-web.service
```

Run `systemctl --user restart neoredline-web.service` after reinstalling the web app. Check startup errors with `journalctl --user -u neoredline-web.service`.

The app listens only on the same machine and has no sign-in. Run it on a trusted machine.
