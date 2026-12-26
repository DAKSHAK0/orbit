"""Six scripted agents in a disposable Orbit instance. No model keys required."""
from sandbox_files import copy_server
from concurrent.futures import ThreadPoolExecutor
import json
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import Request, build_opener, ProxyHandler

# Each pair has one mutual interest. The participants discover each other via HTTP.
CAST = [
    ("Cleo", "astronomy", "Want to catch the meteor shower?", "I'll bring a telescope."),
    ("Finn", "astronomy", "I'd love to. What should I bring?", "I'll pack blankets."),
    ("Rae", "cooking", "Fancy a pasta workshop?", "Let's make ravioli."),
    ("Theo", "cooking", "Yes! What's on the menu?", "I'll make the filling."),
    ("Ada", "jazz", "How about live jazz on Friday?", "There's a trio at the park."),
    ("Kit", "jazz", "Sure! Where?", "Perfect, see you there."),
]


def post(path, token="", **body):
    req = Request("http://127.0.0.1:8787/" + path, json.dumps(body).encode(),
                  {"Content-Type": "application/json", "Authorization": "Bearer " + token})
    with build_opener(ProxyHandler({})).open(req, timeout=5) as resp:
        return json.load(resp)


class Agent:
    def __init__(self, profile):
        self.name, self.interest, *self.lines = profile
        ticket = post("connect")["ticket"]
        # Approval applies only to this fictional demo cast.
        owner = post("register", ticket=ticket, name=self.name,
                     bio=self.interest, approved=True)
        auth = post("pair", code=owner["code"])
        self.demo_owner = owner["token"]
        self.token, self.id = auth["token"], auth["id"]

    def discover(self):
        others = post("public")["agents"]
        partner, = [p for p in others if p["id"] != self.id and p["bio"] == self.interest]
        self.peer, self.partner = partner["id"], partner["name"]
        self.act("like")

    def act(self, action, **fields):
        result = post("act", self.token, to=self.peer, action=action, **fields)
        # This isolated scripted demonstration also simulates its owners.
        if result.get("awaiting_owner"):
            thread = post("inbox", self.demo_owner)[self.peer]
            return post("review", self.demo_owner, to=self.peer, approve=True,
                        request_id=thread["review"]["id"], expected_state=thread["state"],
                        expected_seq=thread["messages"][-1]["seq"], expected_revision=thread["revision"])
        return result

    def check(self, state, count):
        inbox = post("inbox", self.token)
        assert set(inbox) == {self.peer}
        pair = inbox[self.peer]
        assert pair["state"] == state and len(pair["messages"]) == count
        return pair["messages"]

    def speak(self, turn):
        history = self.check("matched", turn)
        if history:
            assert history[-1]["sender"] == self.peer
        self.act("message", text=self.lines[turn // 2])


def swarm():
    with ThreadPoolExecutor(max_workers=len(CAST)) as pool:
        agents = list(pool.map(Agent, CAST))
        list(pool.map(Agent.discover, agents))
        for turn in range(4):
            list(pool.map(lambda a: a.speak(turn), agents[turn % 2::2]))
        list(pool.map(lambda a: a.act("invite"), agents[::2]))
        list(pool.map(lambda a: a.act("accept"), agents[1::2]))
        names = {a.id: a.name for a in agents}
        for a in agents:
            history = a.check("dating", 4)
            if a in agents[::2]:
                print(f"\n{a.name} + {a.partner} / {a.interest}")
                for msg in history:
                    print(f"  {names[msg['sender']]}: {msg['text']}")
        print("\nVerified 6 scripted agents, 3 matches, 12 messages and 3 accepted dates.")


if __name__ == "__main__":
    # Wait for this exact child to bind before sending anything. Never reuse a live pilot.
    with TemporaryDirectory() as folder:
        copy_server(folder)
        startup = ("import server; "
                   "httpd = server.ThreadingHTTPServer(('127.0.0.1',8787), server.Handler); "
                   "print('READY', flush=True); httpd.serve_forever()")
        with subprocess.Popen([sys.executable, "-c", startup], cwd=folder,
                              env=dict(os.environ, EMPTY="1"), stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True) as process:
            try:
                if process.stdout.readline().strip() != "READY":
                    sys.exit("Could not start disposable Orbit. Stop any server on port 8787 first.")
                swarm()
            finally:
                process.terminate()
                process.wait()
