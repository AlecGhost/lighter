# Temporary diagnostic: dump basedpyright's semantic tokens for the Python demo project.
import json, os, subprocess, sys, threading, time, queue

root = os.path.abspath(sys.argv[1])
source_path = os.path.join(root, "app.py")
delay = float(sys.argv[2])
token_types = ["namespace", "type", "class", "enum", "interface", "struct", "typeParameter",
               "parameter", "variable", "property", "enumMember", "event", "function", "method",
               "macro", "keyword", "modifier", "comment", "string", "number", "regexp", "operator",
               "decorator", "constant"]
token_modifiers = ["declaration", "definition", "readonly", "static", "deprecated", "abstract",
                   "async", "modification", "documentation", "defaultLibrary"]
start = time.time()
proc = subprocess.Popen(["basedpyright-langserver", "--stdio"], cwd=root,
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
incoming = queue.Queue()

def reader():
    while True:
        headers = {}
        while True:
            line = proc.stdout.readline()
            if not line:
                return
            line = line.decode().strip()
            if not line:
                break
            key, value = line.split(":", 1)
            headers[key.lower()] = value.strip()
        incoming.put(json.loads(proc.stdout.read(int(headers["content-length"]))))

threading.Thread(target=reader, daemon=True).start()

def send(message):
    body = json.dumps(message).encode()
    proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
    proc.stdin.flush()

def pump(until_id=None, seconds=0.0):
    deadline = time.time() + seconds
    while True:
        try:
            message = incoming.get(timeout=max(0.05, deadline - time.time()) if until_id is None else 30)
        except queue.Empty:
            return None
        method = message.get("method")
        if method:
            print(f"{time.time() - start:6.2f}s <- {method} {json.dumps(message.get('params'))[:200]}")
            if "id" in message:
                result = [None] * len(message["params"]["items"]) if method == "workspace/configuration" else None
                send({"jsonrpc": "2.0", "id": message["id"], "result": result})
        elif message.get("id") == until_id:
            return message
        if until_id is None and time.time() >= deadline:
            return None

uri = "file://" + root
send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "processId": os.getpid(), "rootUri": uri,
    "workspaceFolders": [{"uri": uri, "name": "python"}],
    "capabilities": {
        "window": {"workDoneProgress": True, "showMessage": {}},
        "workspace": {"configuration": True, "workspaceFolders": True},
        "textDocument": {"semanticTokens": {
            "requests": {"range": False, "full": True}, "tokenTypes": token_types,
            "tokenModifiers": token_modifiers, "formats": ["relative"]}}}}})
legend = pump(1)["result"]["capabilities"]["semanticTokensProvider"]["legend"]
print("legend types:", legend["tokenTypes"])
print("legend modifiers:", legend["tokenModifiers"])
send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
text = open(source_path).read()
send({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {"textDocument": {
    "uri": "file://" + source_path, "languageId": "python", "version": 1, "text": text}}})
pump(seconds=delay)
send({"jsonrpc": "2.0", "id": 2, "method": "textDocument/semanticTokens/full",
      "params": {"textDocument": {"uri": "file://" + source_path}}})
data = pump(2)["result"]["data"]
lines = text.splitlines()
line = char = 0
for i in range(0, len(data), 5):
    dl, ds, length, kind, mods = data[i:i + 5]
    line += dl
    char = ds if dl else char + ds
    names = [m for b, m in enumerate(legend["tokenModifiers"]) if mods >> b & 1]
    print(f"{lines[line][char:char + length]!r:12} {legend['tokenTypes'][kind]:16} {names}")
proc.kill()
