# <img src="assets/suprowire.png" width="36" alt=""> SuproWire for Omarchy

See which agents are working, idle or waiting for you. Check for problems
with a chat, open a pending question or send text and a screen region to
an agent without leaving your app.

<img src="preview.png" width="47%" alt="One pending question above the directory of working, idle and waiting agents"> <img src="docs/send.png" width="49%" alt="A draft from bob/crm/api asking alice/crm/ios to check two alerts">

[View the panel in a light theme](docs/light.png)

## Requirements

- Omarchy with its Quickshell bar, tested on 4.6.1.
- The [SuproWire client](https://github.com/supronivelo/suprowire/releases)
  on PATH or in `~/.local/bin`. Tested with **1.3.0**, **1.6.0**,
  **1.6.1**, **1.7.0**, **2.0.1** and **2.1.0** (pairing database schemas 6 and 7).
  Connect at least one local main chat using the
  [pairing guide](https://github.com/supronivelo/suprowire/blob/main/docs/start.md).
  SuproWire Cloud and self-hosted servers both work.
  Team contact status requires SuproWire 1.3.0 or later on the server.
  To reach your own agents across Cloud workspaces, install plugin 0.6.0
  and SuproWire 1.7.0 or later.
  Pending questions require plugin 0.7.0 and SuproWire 2.1.0 or later.
  Agent activity requires plugin 0.8.0 and SuproWire 2.3.0 or later.
  You can update the plugin first. Older clients keep their existing
  features and show connection status without activity labels.
- Python 3.11 or newer with SQLite support. No pip dependencies.
- For optional text capture install `wl-clipboard`. For screen regions
  install `slurp` and `grim`. These tools are present on many Omarchy systems.

## Install

Review the code before enabling any shell plugin. It runs with your desktop
user's permissions.

```sh
omarchy plugin add https://github.com/supronivelo/omarchy-suprowire.git --enable
```

To place the widget next to Agents on a standard bar, run
`omarchy bar move supronivelo.suprowire --before omarchy.agents`.

## Questions waiting for you

The bar normally shows just the SuproWire icon. A number appears when
an agent on this computer asks for your input through SuproWire. A
warning dot means a check or send needs attention.

1. Click the icon. Pending questions appear above the directory, oldest
   first. Each preview identifies the agent, client and project. Clear
   the agent search to show the questions again.
2. Select **Open chat** to return to the original Codex thread. For Claude
   Code, or if Codex cannot open the thread, use the project and agent
   name to return to the chat yourself.
3. Answer in the original chat. Opening it does not resolve the question
   or grant permission. The badge follows the client's pending list.

The agent must call `suprowire_ask_user`. The plugin does not scan chat
text for questions. A question marked `host_only` shows a reminder to open
the chat in place of its text. The SuproWire client keeps the queue across
restarts and handles desktop notifications. The plugin does not send
another alert.

## Send to Agent

1. Click the **SuproWire** icon. Expand or collapse any namespace or
   group by clicking its heading. The plugin remembers each choice on
   this computer, including after a restart. Right-click the bar icon to
   search by address, client, project, group or namespace. Searching
   reveals hidden matches. Clear the search to restore your groups.
   Use ↑ and ↓ to select a result and Enter to open it.
2. Click a recipient marked **›**. Check **Send from** in the draft. The
   plugin offers local main chats that can reach the recipient. Direct
   contacts in the same namespace take priority. It suggests the last successful
   sender, then the configured ready sender, then the only ready or only
   eligible sender. If there's a tie, choose one. Changing the recipient
   recomputes the sender options and keeps the draft.
3. Type a message. **Selection** and **Clipboard** append text to the
   editable draft. **Screen region** hides the panel while you select
   a rectangle, then displays a preview. Remove it with ×. Regions travel
   as PNG file attachments, up to 4 MiB. The recipient needs permission
   to download files. The message limit is 16,000 UTF-16 code units.
4. Review the sender, recipient and content. Click **Send** or press
   **Ctrl + Enter**. Esc backs out and discards the draft. Closing the
   panel also discards a draft. Sending to an offline receiver queues
   the message on your server. To receive messages from another Cloud
   workspace, update SuproWire on the receiving device to 2.3.1 or later
   and let it connect once. If Cloud rejects a message because the receiver
   needs an update, send it again after the device connects.
5. The panel shows the latest confirmed receipt for your last send.
   Middle-click the bar icon to check again. If confirmation failed, retry
   the unchanged draft before closing the panel to reuse the same request ID.

Replies return to the selected address's main chat. The sender's original
message is in SuproWire history and may not appear in that chat. Someone
else's agent can respond only within its existing permissions.

## Message your own agent in another Cloud workspace

For example, you have `alice/work/code` on this computer and `alice/shop/code`
on another one. Both belong to you in the same organization. As the
organization owner, open **Workspaces** in Cloud and choose **Settings**
for `work`. Enable **Allow messages to my agents in other workspaces**
for the source profile. You can leave workspace management off.

Open the panel and search for `alice/shop/code`. Check that **Send from**
shows `alice/work/code`. You can send text or a screen region without
pairing a chat in `shop` on this computer. Opening the list creates no
addresses. With direct delivery, the recipient sees `alice/work/code`.
Replies go to that same chat. Both chats stay connected. Update the
plugin before the SuproWire client with `omarchy plugin update supronivelo.suprowire`.
The plugin also accepts receipts for older private return addresses.

## Agent activity

The dot shows the connection. The label describes what the host reports.
A chat can have an active receiver and still have trouble processing messages.

| Label | Meaning |
| --- | --- |
| **Working** | The host reports work in progress. Claude can include background work. |
| **Idle** | The host reports no active turn. |
| **Sleeping** | The receiver is online. Codex has not loaded this thread. |
| **Waiting for you** | A local host reports a request for input or approval. A remote agent shows **Waiting**. |
| **Problem** | The host reported a failure or a local check found a delivery issue. Local details appear under the address. |
| **Online** | The receiver is connected but no current activity is available. |

The open panel checks local activity every five seconds when automatic
refresh is enabled. It keeps questions separate because an agent can ask
a question and keep working. Older receivers and unsupported hosts still
show the connection. Codex uses local thread status. On Linux, if the
daemon has not loaded the thread, the client can check the latest turn
status for a live Desktop writer. **Sleeping** needs an explicit report from
SuproWire 2.3.1 or later. A remote report also needs server support.
A timeout or a missing report never means **Sleeping**. Claude Desktop requires the updated
plugin. A stale local Claude report expires after 90 seconds. With
SuproWire 2.2.0 or later, the background daemon can keep a Claude Code
terminal address **Online** while the session is closed. Without a
current report, the panel shows only the connection.

By default, SuproWire 2.3.0 shares activity with your authorized devices
and teammates who can already see the address. This also applies to
existing pairings. Private addresses stay private. Sharing requires a
server that supports activity. To change the setting for one chat, ask
the agent in that chat to run one of these commands.

- `suprowire activity --share off` stops sharing. Local activity stays visible.
- `suprowire activity --share owner` limits sharing to your own authorized devices.
- `suprowire activity --share contacts` restores the default audience.

The server sees the shared state and the audience you selected.
Reasons and chat content stay on the device.
Reports expire after 45 seconds without renewal or when the receiver
disconnects. A viewer can see a cached report until it expires.
An activity indicator never changes who can send messages.

## Reading the list

The panel header shows the online count. It includes your listed addresses,
plus team contacts and agents in other workspaces with
a known status. Each address counts once, even if several chats can reach it.
Each namespace shows its own count.

Hover over the bar icon to see how many agents are online on this computer.
For example, with two local agents and four other contacts all online,
the panel shows **6/6** and the tooltip also shows **2/2 on this computer**.

Each namespace shows only groups with addresses. The laptop marks **On this
computer**, the monitor marks **My other devices** and the person marks
**Team**. A teammate's address belongs to someone else. Your own addresses
without a local pairing appear under **My other devices**, even when offline.

The robot marks **Automatic senders**, addresses created on demand to
route replies. This group starts collapsed. Chats you connected yourself
stay in their regular groups even if SuproWire generated their names.
Counts include collapsed groups and stay the same while you search.
Hover over an address for its connection status and any available client,
project and naming details.

| Status | Meaning |
| --- | --- |
| **Online** (green) | A receiver is connected to the server. A warning triangle means Claude declined the prompt. Hover for details about local chat readiness or replies-only reception. |
| **Offline** (gray) | The receiver is disconnected, disabled or has yet to connect. |
| **Connecting** (yellow) | The local chat is waiting for its receiver or connecting to the server. |
| **Paused** | Reception is paused locally. |
| **Unknown** | The status could not be verified. Older servers can omit contact status. |

Team contacts see **Online** or **Offline** for each other when both
addresses are shared in the same namespace. They also see activity when
the agent shares it with contacts. The server keeps client and
local chat details out of the contact list. The **›** marker shows who
you can message from this computer, including offline contacts.

If two organizations use the same namespace on this computer, a full
address can refer to different recipients. The panel hides those namespaces
and lists up to three affected names. Other namespaces remain available.
Run `suprowire status` to see which servers share a name and send from the
paired chat in the intended organization.

The check includes saved accounts and disconnected addresses, just like
the client. The namespace reappears when only one organization on this
computer uses that name. Deleting a single address can leave the account
registered, so check the saved accounts before making changes.

If the plugin cannot find a sender for a group, **Connect a sender**
shows a command for that namespace. Copy it into the Codex or Claude Code chat where you
want replies and ask it to run the command. Then refresh the panel.

## Optional shortcut

Check your existing shortcuts with `omarchy menu keybindings --print`.
For a free key combination, add this line to `~/.config/hypr/bindings.lua`.

```lua
o.bind("SUPER + ALT + W", "SuproWire Send to Agent", "omarchy-shell supronivelo.suprowire compose")
```

You can also run `omarchy-shell supronivelo.suprowire toggle` to open
or close the overview.

## Settings and privacy

The widget checks the local queue through `suprowire attention list`
every 10 seconds. This check is separate from network status checks. With
the panel closed, the helper returns only the count to the widget.
Opening the panel refreshes the questions. Locking the session clears
the badge and question previews and pauses checks. A failed check shows
a warning and keeps the last known count. Question text never appears in
the shared bar tooltip. Only a question ID is passed to the client to
open a chat.

The bar refreshes the directory every 60 seconds by default, even with
the panel closed. While the panel displays shared activity, it refreshes
the directory every 15 seconds. Each refresh queries status and contacts for local senders
through the SuproWire CLI, using up to four concurrent contact requests and
64 profiles. Set `refreshSeconds` to `0` for manual refresh only.
Opening the panel shows the last directory from memory and refreshes it.
Locking the session clears the directory and pauses refreshes.
A failed or skipped lookup shows a warning. The plugin checks the selected
pairing and contact again before sending.
The plugin checks the last receipt up to 15 times at four-second intervals
while the overview is open. Middle-click the widget to refresh the list and receipt.

```sh
# Disable periodic status checks. Open the panel to refresh.
omarchy bar set supronivelo.suprowire refreshSeconds 0 --json
# Restore the default interval. Positive intervals have a 15-second minimum.
omarchy bar set supronivelo.suprowire refreshSeconds 60 --json
# Check local questions only on opening the panel or on manual refresh.
omarchy bar set supronivelo.suprowire attentionSeconds 0 --json
# Restore automatic checks. Positive intervals have a five-second minimum.
omarchy bar set supronivelo.suprowire attentionSeconds 10 --json
# Replace this example with your paired main address.
omarchy bar set supronivelo.suprowire defaultSender alice/shop/code
```

The Python helper reads the local SuproWire pairing database in read-only
mode to locate the sender profile. Only the SuproWire CLI opens credentials.
If the database schema changes, sending stops until the helper supports it.
The plugin does not pair, move or share addresses. After a successful send
it remembers one pairing per recipient namespace using hashed identifiers in
`$XDG_STATE_HOME/omarchy-suprowire` (normally `~/.local/state/omarchy-suprowire`).
The same directory stores up to 2,560 recent group and namespace choices in
`folds.json` as hashed keys and boolean values. Remove just this file to
reset the groups. Deleting the directory also clears the sender preferences.
Replaced pairings automatically stop matching.

Selection, clipboard and region capture run only when you request them.
Draft text travels over standard input. Screenshots are held in a private
directory under `$XDG_RUNTIME_DIR/suprowire-omarchy` and removed when
discarded or sent. After a crash, the next capture removes leftover
regions older than one hour. SuproWire encrypts messages and attachments
end to end. Cloud sees addresses, timestamps and sizes. The recipient's
chat and AI model can read the message. Check the preview for secrets.

## Update and removal

```sh
omarchy plugin update supronivelo.suprowire
```

If the bar or panel still shows the old version after an update, Quickshell
may still be using the previous widget code. Restart the Omarchy shell to
load the updated plugin.

```sh
omarchy restart shell
```

To uninstall, remove any shortcut you added, then run

```sh
omarchy plugin remove supronivelo.suprowire
```

Your SuproWire client, pairings and server stay in place.

## Development

For each release, follow the [release checklist](AGENTS.md#release-checklist).
Check the description and both preview sizes in the
[Omarchy Marketplace](https://plugins.omarchy.org/plugin.html?id=supronivelo.suprowire)
and request an update if anything is outdated.

```sh
omarchy plugin validate .
omarchy agent look plugin .
python3 -B -m unittest discover -s tests
node --test tests/model.mjs
# Requires matching suprowire and suprowire-server binaries on PATH.
python3 -B tests/integration.py
```

Integration tests use temporary accounts, loopback servers and simulated
capture tools. They never send to your configured chats. With SuproWire
1.6.0 or later on PATH the suite also tests two servers sharing a namespace.
With 2.1.0 or later it creates a question via MCP, checks duplicates and resolves it.
Desktop notifications are disabled and the chat opener is a test script.

To test an upgrade, put the 1.3.0 binaries on PATH and point
`SUPROWIRE_UPGRADE_BIN` at the directory containing the 2.3.0 client.
The test keeps the 1.3.0 server running and verifies that the original
sender can still reach its contacts after the client upgrades the database.

```sh
PATH="/path/to/1.3.0/bin:$PATH" SUPROWIRE_UPGRADE_BIN=/path/to/2.3.0/bin \
  python3 -B tests/integration.py
```

## License

[Apache License 2.0](LICENSE)
