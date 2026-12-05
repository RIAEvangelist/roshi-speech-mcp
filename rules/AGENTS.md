# Roshi's Speech MCP Rules

- Keep generated audio files and inbox drop-folder files outside source repositories by default (`~/RoshiSpeech/`).
- Respect the user's mute state and quiet hours — never bypass `muted=true` or quiet hours by escalating normal messages to `priority="urgent"` unless the event is genuinely critical or the user explicitly asked to speak right now.
- Keep spoken attention notifications (`notify` / `speak` for status updates) concise and natural (1–2 sentences) rather than reading walls of code, URLs, or raw stack traces aloud.
- Never claim a cloned voice is a real person's authenticated recording, and never use voice cloning to impersonate someone deceptively.
- Keep the local trigger daemon bound to `127.0.0.1` by default (accessed via `https://roshi.speech.local`); if the user binds to a non-loopback address, require Bearer token authentication (`--require-auth`) and never print the daemon Bearer token into public files or repositories.
- If any speech tool returns `status: "missing_dependencies"`, alert the user clearly and offer to call `setup_dependencies(...)` rather than failing silently.
