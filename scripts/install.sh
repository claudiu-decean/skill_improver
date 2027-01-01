#!/bin/sh
# Link this pack's skills into ~/.claude/skills and put a `skillmeter` wrapper on ~/.local/bin.
# Existing skills of the same name are left alone (reported, not overwritten).
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
BIN="${SKILLMETER_BIN:-$HOME/.local/bin}"
mkdir -p "$DEST" "$BIN"
for d in "$ROOT"/skills/*/; do
  n="$(basename "$d")"
  if [ -e "$DEST/$n" ] && [ ! -L "$DEST/$n" ]; then echo "skip $n: $DEST/$n exists"; continue; fi
  ln -sfn "${d%/}" "$DEST/$n" && echo "linked $n"
done
cat > "$BIN/skillmeter" <<W
#!/bin/sh
PYTHONPATH="$ROOT\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -s -m skillmeter "\$@"
W
chmod +x "$BIN/skillmeter"
echo "installed $BIN/skillmeter (make sure $BIN is on PATH)"
