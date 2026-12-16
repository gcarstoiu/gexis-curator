# 0033 A setting to stop asking for the password at home

- **Date:** 2026-12-16
- **Decided by:** George (paraphrased, not his exact words); the details are Claude's calls for his review under [0029](0029-claude-merges-and-carries-on.md)
- **Status:** Accepted
- **Amends:** [0019](0019-password-at-first-start.md)

## Decision

Settings → Access has a setting that lets devices on the home network open the curator without the password.

## Intent

George asked for it in Claude Code on 16 December 2026, while looking at a preview from his own network.

## Claude's calls, for George's review

- **Asked by default.** The password is still set at first start (0019), and the setting starts on "ask".
- **Stopping asking needs the current password.** Someone at a browser left logged in can't open the curator to the whole network. Asking again takes effect at once, with no password. Wrong passwords count towards the same wait as logging in.
- **What counts as home:** a request that comes straight from a private address: IPv4 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 127.0.0.0/8; IPv6 ::1, fc00::/7, fe80::/10. Shared address space (100.64.0.0/10, used by carriers and VPNs such as Tailscale) is not home.
- **Never through a reverse proxy.** A proxy on the same server makes every visitor look local, so a request carrying `Forwarded`, `X-Forwarded-For`, `X-Forwarded-Host`, `X-Real-IP` or `Via` always gets the password.
- **A caveat, said on screen:** this relies on the curator seeing each device's own address. Docker's usual port publishing keeps it. If the curator's port is opened to the internet directly, through a set-up that hides the visitor's address, outside visitors could look local; the sheet says to keep asking then.
- **A device let in at home has nothing to log out of:** Settings shows "This device: At home: let in without the password" instead of Log out. Changing the password still needs the current one.
- Drawn on the canvas first (versions 64 and 65); `design/screens/Settings.dc.html`.

## Consequences

- The curator's own settings get a table (`settings`, schema 15).
- The security model in [ARCHITECTURE.md](../ARCHITECTURE.md) gains an exception, chosen by the user.
