#!/bin/sh
# Symlinks core dotfiles from this repo into $HOME. Works under `sh ./init_bash.sh`,
# `bash init_bash.sh`, or `zsh init_bash.sh` — POSIX sh syntax only, no bashisms.
set -eu

DOTFILES_DIR="$(cd "$(dirname "$0")" && pwd)"

link() {
  src="$DOTFILES_DIR/$1"
  dst="$HOME/${2:-$1}"
  if [ -e "$dst" ] || [ -L "$dst" ]; then
    if [ "$(readlink "$dst" 2>/dev/null || true)" = "$src" ]; then
      echo "ok:      $dst"
      return
    fi
    mv "$dst" "$dst.bak"
    echo "backed up existing $dst -> $dst.bak"
  fi
  ln -s "$src" "$dst"
  echo "linked:  $dst -> $src"
}

for f in .bashrc .aliases \
         .tmux.conf .dircolors \
         .gitconfig .gitaliases .gitmorealiases .gitignore_global; do
  link "$f"
done

mkdir -p "$HOME/.config"
link .config/nvim

# herdr keeps sockets/logs in ~/.config/herdr, so link only the config file
mkdir -p "$HOME/.config/herdr"
link .config/herdr/config.toml

# yolo/tame in .aliases expect $HOME/sys-prompt.md
link ai/sys-prompt.md sys-prompt.md

# Spoons/ stays local to ~/.hammerspoon
mkdir -p "$HOME/.hammerspoon"
link .hammerspoon/init.lua .hammerspoon/init.lua
