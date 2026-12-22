# Homebird on a Mac

Status: the installer has not been run on a real Mac yet. If something fails, please open an issue.

You need macOS 12 or newer and your normal user account. No administrator password, Homebrew or
Python is needed.

## Install

1. Download the project (Code, Download ZIP) and unzip it.
2. Open Terminal, type `bash ` (with a space), drag the file `mac/install.sh` into the window and
   press Return.

It downloads Python and the video tools (about 90 MB) and checks them against the checksums written
in the script. Then it creates the app **Homebird** in the Applications folder of your home folder
and opens it. Homebird starts by itself when you log in. It works while the Mac is on and awake.

In Settings, sign in with your ChatGPT account.
For private access from your phone, see the [iPhone guide](iphone.md).

## Your files

- `Homebird/Media` in your home folder: put here the videos you want to edit.
- `Homebird/Ready`: finished videos and invoice files.
- `~/Library/Application Support/Homebird`: settings, database and log.

The first two are outside Desktop, Documents and Downloads because macOS protects those folders.
You can change them in `config.toml`.

## Update and remove

Run a newer copy of `mac/install.sh` to update: settings and data stay. If the new version does not
start, the previous one is put back.

`bash mac/install.sh --remove` removes the app and stops the service. It keeps your data; delete the
folders above if you want that gone too.

## Licences

ffmpeg is GPL software. It is downloaded from its builder's site, not distributed by Homebird.
