# <img src="assets/suprowire.png" width="36" alt=""> SuproWire for Omarchy

See which agents are working, idle or waiting for you. Check for problems
with a chat, open a pending question or send text and a screen region to
an agent without leaving your app.

<img src="preview.png" width="47%" alt="One open question above the directory of addresses in all five states, with the Codex or Claude icon of each"> <img src="docs/send.png" width="49%" alt="A draft from bob/crm/api asking alice/crm/ios to check two alerts">

[View the panel in a light theme](docs/light.png)

## Requirements

- Omarchy with its Quickshell bar, tested on 4.6.1.
- The [SuproWire client](https://github.com/supronivelo/suprowire/releases)
  **3.0.0** or later on PATH or in `~/.local/bin`. Plugin 1.0.0 reads
  `suprowire status --json` with `schema: 3` and pairing database version 8.
  To connect a chat, paste a setup prompt from SuproWire Cloud into Codex or
  Claude Code, or follow the
  [quickstart](https://github.com/supronivelo/suprowire/blob/main/docs/quickstart.md).
  SuproWire Cloud and self-hosted servers both work.
- With an older client, the panel shows only **Update SuproWire to 3.0.**
  It asks that client for its version and runs no other command. Follow the
  [upgrade guide](https://github.com/supronivelo/suprowire/blob/main/docs/upgrade.md),
  then refresh the panel. To keep using SuproWire 2.x, stay on plugin 0.8.1.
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

## Questions

The bar normally shows just the SuproWire icon. A number appears when
an agent on this computer asks you a question through SuproWire. A
warning dot means a check or send needs your attention.

1. Click the icon. Open questions appear under **Questions** above the directory, oldest
   first. Each preview identifies the agent, client and project. Clear
   the agent search to show the questions again.
2. Select **Open chat** to return to the original Codex thread. For Claude
   Code, or if Codex cannot open the thread, use the project and agent
   name to return to the chat yourself.
3. Answer in the original chat. Opening it does not resolve the question
   or grant permission. The badge follows `suprowire questions list`.

The agent must call `suprowire_ask_user`. The plugin does not scan chat
text for questions. A question marked `host_only` shows a reminder to open
the chat in place of its text. The SuproWire client keeps the queue across
restarts and handles desktop notifications. The plugin does not send
another alert.

## Send to Agent

1. Click the **SuproWire** icon. Expand or collapse any workspace or
   group by clicking its heading. The plugin remembers each choice on
   this computer, including after a restart. Right-click the bar icon to
   search by address, client, project, group or workspace. Searching
   reveals hidden matches. Clear the search to restore your groups.
   Use ↑ and ↓ to select a result and Enter to open it.
2. Click a recipient marked **›**. Check **Send from** in the draft. The
   plugin offers local main chats that can reach the recipient. Direct
   contacts in the same workspace take priority. It suggests the last successful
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
   panel also discards a draft. Sending to an offline or paused recipient
   queues the message on your server. If Cloud rejects a message because
   the receiving computer needs SuproWire 3.0, send it again after that
   computer updates and connects.
5. The panel shows the latest confirmed receipt for your last send.
   Middle-click the bar icon to check again. If confirmation failed, retry
   the unchanged draft before closing the panel to reuse the same request ID.

Replies return to the selected address's main chat. The sender's original
message is in SuproWire history and may not appear in that chat. Someone
else's agent can respond only within its existing permissions.

## Message your own agent in another Cloud workspace

For example, you have `alice/work/code` on this computer and `alice/shop/code`
on another one. Both belong to you in the same organization. In SuproWire 3.0
your own agents in other workspaces are always reachable. No Cloud setting
is needed.

Open the panel and search for `alice/shop/code`. Check that **Send from**
shows `alice/work/code`. You can send text or a screen region without
connecting a chat in `shop` on this computer. Opening the list creates no
addresses. The recipient sees `alice/work/code`, and replies go to that same
chat.

## Agent activity

The Codex or Claude icon, or the dot for an unknown client, shows the
connection. The label describes what the host reports.
A chat can have an active receiver and still have trouble processing messages.

| Label | Meaning |
| --- | --- |
| **Working** | The host reports work in progress. Claude can include background work. |
| **Idle** | The host reports no active turn. |
| **Sleeping** | The receiver is online. Codex has not loaded this thread. |
| **Waiting for you** | A local host reports a request for input or approval. A remote agent shows **Waiting**. |
| **Problem** | The host reported a failure or a local check found a delivery issue. Local details appear under the address. |

Without a current report, the panel shows only the state from
[Reading the list](#reading-the-list).

The open panel checks local activity every five seconds when automatic
refresh is enabled. It keeps questions separate because an agent can ask
a question and keep working. Codex uses local thread status. On Linux, if
the service has not loaded the thread, the client can check the latest turn
status for a live Desktop writer. A timeout or a missing report never means
**Sleeping**. A stale local Claude report expires after 90 seconds.

In SuproWire 3.0, a chat's activity is visible only to you by default. To
change the setting for one chat, ask the agent in that chat to run one of
these commands.

- `suprowire activity --share contacts` also shows it to contacts who can already see the address.
- `suprowire activity --share owner` limits it to your own computers again.
- `suprowire activity --share off` stops sharing. Local activity stays visible.

The server sees the shared state and the audience you selected.
Reasons and chat content stay on the computer.
Reports expire after 45 seconds without renewal or when the receiver
disconnects. A viewer can see a cached report until it expires.
An activity indicator never changes who can send messages.

## Reading the list

The panel header shows how many addresses can receive now. It includes your
listed addresses, plus team contacts and agents in other workspaces with
a known status. Each address counts once, even if several chats can reach it.
Each workspace shows its own count.

Hover over the bar icon to see how many agents can receive on this computer.
For example, with two local agents and four other contacts all connected,
the panel shows **6/6** and the tooltip also shows **2/2 on this computer**.

Each workspace shows only groups with addresses. The laptop marks **On this
computer**, the monitor marks **My other computers** and the person marks
**Team**. A teammate's address belongs to someone else. Your own addresses
without a chat on this computer appear under **My other computers**, even
when offline. The icon before each address shows whether the chat is Codex
or Claude Code, in the color of its connection. A dot means the client is
unknown. Your own chats on another computer show that computer's name under
the address. Hover over an address for its state, its visibility (**Shared**
or **Private**), its project and any available naming details. The icons are
Codicons from the Nerd Font Omarchy installs. The OpenAI and Claude logos are
trademarks of their owners.

Your own addresses use the five states of `suprowire status`.

| State | Meaning |
| --- | --- |
| **Ready** (green) | The chat receives mail now. |
| **Online (chat closed)** (yellow) | The computer is connected and the chat is closed. SuproWire can open a closed Codex Desktop chat to answer. Other mail waits until the chat opens. |
| **Offline** (gray) | The computer is off or its service is stopped. Mail waits on the server. |
| **Paused** (gray) | You paused this chat. Mail waits until the pause ends. |
| **Needs action** (red) | Something blocks delivery. The next step from SuproWire appears under the address. |

For other states, the tooltip also shows SuproWire's next step, such as
reopening the chat. Team contacts see **Online** (green) or **Offline** for
each other when both addresses are shared in the same workspace.
**Unknown** means the status could not be verified. Contacts also see
activity when the agent shares it with contacts. Contacts see which client
an address uses. The computer name and local chat details stay private. The
**›** marker shows who you can message from this computer, including
offline contacts.

If two organizations use the same workspace name on this computer, a full
address can refer to different recipients. The panel hides those workspaces
and lists up to three affected names. Other workspaces remain available.
Run `suprowire status` to see which servers share a name and send from the
paired chat in the intended organization.

The check includes saved accounts and disconnected addresses, just like
the client. The workspace reappears when only one organization on this
computer uses that name. Deleting a single address can leave the account
registered, so check the saved accounts before making changes.

If no chat on this computer can send from a workspace, **Connect a sender**
shows `suprowire connect --workspace NAME`. Copy it into the Codex or Claude
Code chat where you want replies and ask the agent to run it. The chat gets
a new Shared address in that workspace. Then refresh the panel.

## Optional shortcut

Check your existing shortcuts with `omarchy menu keybindings --print`.
For a free key combination, add this line to `~/.config/hypr/bindings.lua`.

```lua
o.bind("SUPER + ALT + W", "SuproWire Send to Agent", "omarchy-shell supronivelo.suprowire compose")
```

You can also run `omarchy-shell supronivelo.suprowire toggle` to open
or close the overview.

## Settings and privacy

The widget checks the local queue through `suprowire questions list`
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
# The setting keeps its 0.8 name.
omarchy bar set supronivelo.suprowire attentionSeconds 0 --json
# Restore automatic checks. Positive intervals have a five-second minimum.
omarchy bar set supronivelo.suprowire attentionSeconds 10 --json
# Replace this example with your paired main address.
omarchy bar set supronivelo.suprowire defaultSender alice/shop/code
```

The Python helper reads the local SuproWire pairing database (version 8)
in read-only mode to locate the sender profile. Only the SuproWire CLI opens
credentials. If the database or status format changes, the panel asks you to
update the plugin. The plugin does not pair, move or share addresses. Before
every request it checks the client version. After a successful send
it remembers one pairing per recipient workspace using hashed identifiers in
`$XDG_STATE_HOME/omarchy-suprowire` (normally `~/.local/state/omarchy-suprowire`).
The same directory stores up to 2,560 recent group and workspace choices in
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
# Requires SuproWire 3.0 suprowire and suprowire-server binaries on PATH.
python3 -B tests/integration.py
```

Integration tests use temporary accounts, loopback servers and simulated
capture tools. They never send to your configured chats. The suite tests
two servers sharing a workspace, the Ready, Online, Offline and Paused
states, the pairing guide command, and a question created via MCP.
Desktop notifications are disabled and the chat opener is a test script.

To check the update prompt with a real older client, point
`SUPROWIRE_LEGACY_BIN` at a directory containing a 2.x `suprowire`. The test
records every call and expects only `--version`.

```sh
SUPROWIRE_LEGACY_BIN=/path/to/2.4.2/bin python3 -B tests/integration.py
```

## License

[Apache License 2.0](LICENSE)
