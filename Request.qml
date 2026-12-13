import QtQuick
import Quickshell.Io

// One process per operation. Arguments never pass through a shell.
Process {
  id: job
  property string program: "wire.py"
  property string input: ""
  signal result(var data)

  function start(args, body) {
    if (running) return
    const script = decodeURIComponent(String(Qt.resolvedUrl(program)).replace(/^file:\/\//, ""))
    command = ["python3", "-B", script].concat(args)
    input = body || ""
    stdinEnabled = body !== undefined
    running = true
  }

  onStarted: {
    if (stdinEnabled) {
      write(input)
      input = ""
      stdinEnabled = false
    }
  }
  stdout: StdioCollector { id: output; waitForEnd: true }
  onExited: function(code) {
    input = ""
    let answer
    try {
      if (output.text.length <= 1048576) answer = JSON.parse(output.text)
    } catch (_) {}
    result(answer && typeof answer.ok === "boolean" ? answer : { ok: false, error: "failed" })
  }
}
