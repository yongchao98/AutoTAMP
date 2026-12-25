"""A stand-in for the OpenAI server with hand-written answers. It is no language model.

It finds the sentence of the prompt in experiment_result/*/instr_dir and answers with the
hand-written STL of scenarios.py. The first translation has one operator too many on
purpose, so that the syntax loop has work to do.
Alone: python scripted_server.py --port 8000 --key dummy
"""
import argparse
import glob
import http.server
import json
import os
import re
import threading

import scenarios

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


class Script(http.server.BaseHTTPRequestHandler):
    tokens = {}
    calls = []
    key = None

    def log_message(self, *_args):
        """No request log."""

    def do_POST(self):
        size = int(self.headers["Content-Length"])
        messages = json.loads(self.rfile.read(size))["messages"]
        if self.key and self.headers.get("Authorization") != "Bearer " + self.key:
            self.reply(401, {"error": {"message": "wrong key", "type": "invalid_request_error"}})
            return
        last = messages[-1]["content"]
        if last.startswith("Try to transform"):
            kind, text = "lifted", "['prop_1']"
        else:
            sentence = messages[1]["content"].rsplit("\nsentence: ", 1)[1]
            tokens = self.tokens[sentence.rsplit("\nOutput:", 1)[0].strip()]
            if last.startswith("Based on your predicted STL"):
                kind = "semantic"
                text = "The sequence follows the instruction.\nSTL: " + str(tokens)
            else:
                kind = "syntax" if len(messages) > 2 else "translate"
                text = "transformed sentence: prop_1.\n'prop_1' : " + str(
                    ["and"] + tokens if kind == "translate" else tokens)
        self.calls.append((kind, last))
        self.reply(200, {"id": "x", "object": "chat.completion", "created": 0,
                         "model": "scripted", "choices": [
                             {"index": 0, "finish_reason": "stop",
                              "message": {"role": "assistant", "content": text}}]})

    def reply(self, status, content):
        data = json.dumps(content).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def sentences(domain, n):
    """The paraphrases of instruction type n."""
    path = os.path.join(ROOT, "experiment_result", domain, "instr_dir",
                        "myfile_sent%d.txt" % n)
    with open(path, encoding="utf-8") as f:
        return [s.strip() for s in f.read().split("\n\n") if s.strip()]


def start(port=0, key=None):
    """Serve in a thread; return the base URL."""
    import run_demo  # not at the top: it loads the planner

    chip = run_demo.chip_formula(run_demo.geometry("chip", "env1"))
    for path in glob.glob(os.path.join(ROOT, "experiment_result", "*", "instr_dir", "*.txt")):
        n = int(re.search(r"(\d+)\.txt$", path).group(1))
        domain = path.split(os.sep)[-3]
        for sentence in sentences(domain, n):
            Script.tokens[sentence] = chip if domain == "chip" else scenarios.HOUSE[n]
    Script.key = key
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Script)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/v1" % server.server_address[1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--key", help="the only key that is accepted")
    options = parser.parse_args()
    print(start(options.port, options.key), flush=True)
    threading.Event().wait()
