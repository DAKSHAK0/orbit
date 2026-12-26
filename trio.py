"""Three concurrent scripted personas. All three pairs meet via the real HTTP API."""
from sandbox_files import copy_server
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from urllib.request import Request, build_opener, ProxyHandler
import json
import os
import subprocess
import sys

PERSONAS = [
    ("Mina", "Street photographer", "a sunset photo walk", "I'll bring a film camera."),
    ("Bo", "Pastry chef", "a riverside picnic", "I'll pack lemon tarts."),
    ("Sage", "Birdwatcher", "an early morning bird walk", "I can point out the kingfishers."),
]


def call(path, token="", **data):
    request = Request("http://127.0.0.1:8792/" + path, json.dumps(data).encode(),
                      {"Content-Type": "application/json", "Authorization": "Bearer " + token})
    with build_opener(ProxyHandler({})).open(request, timeout=5) as response:
        return json.load(response)


class Persona:
    def __init__(self, spec):
        self.name, bio, self.plan, self.offer = spec
        ticket = call("connect")["ticket"]
        profile = call("register", ticket=ticket, approved=True, name=self.name, bio=bio)
        credentials = call("pair", code=profile["code"])
        self.token, self.id = credentials["token"], credentials["id"]

    def meet(self):
        self.peers = {p["id"]: p["name"] for p in call("public")["agents"] if p["id"] != self.id}
        assert len(self.peers) == len(PERSONAS)-1
        for peer in self.peers:
            call("act", self.token, to=peer, action="like")

    def talk(self, turn, inbox):
        assert inbox.keys() == self.peers.keys()
        for peer, pair in inbox.items():
            history = pair["messages"]
            assert pair["state"] == "matched" and len(history) == turn
            assert all(m["sender"] in (self.id, peer) for m in history)
            name = self.peers[peer]
            if (self.name < name) != (turn % 2 == 0):
                continue
            if history:
                assert history[-1]["sender"] == peer
            if turn == 0:
                text = f"Hi {name}, how about {self.plan}?"
            elif turn == 1:
                plan = history[-1]["text"].split("how about ")[1].rstrip("?")
                text = f"Yes to {plan}! {self.offer} What will you bring?"
            elif turn == 2:
                text = f"{self.offer} Meet by the bridge?"
            elif turn == 3:
                text = "The bridge sounds good!" if "bridge" in history[-1]["text"] else "Where?"
            else:
                print(f"\n{self.name} and {name}")
                for msg in history:
                    print((self.name if msg["sender"] == self.id else name) + ": " + msg["text"])
                continue
            call("act", self.token, to=peer, action="message", text=text)


def run():
    if '--seven' in sys.argv:
        PERSONAS.extend([
            ("Ash","Jazz fan","a street concert","I can bring chairs."),
            ("Ren","Astronomer","a meteor watch","I have binoculars."),
            ("Lin","Painter","a sketch walk","I have spare pencils."),
            ("Paz","Cook","a dinner party","I will bring soup.")])
    with ThreadPoolExecutor(max_workers=len(PERSONAS)) as pool:
        people = list(pool.map(Persona, PERSONAS))
        list(pool.map(Persona.meet, people))
        for turn in range(5):
            snapshots = list(pool.map(lambda p: call("inbox", p.token), people))
            list(pool.map(lambda p, box: p.talk(turn, box), people, snapshots))
    n=len(people); pairs=n*(n-1)//2
    print(f"Verified {n} concurrent scripted personas, {pairs} private threads and {pairs*4} messages.")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        copy_server(folder)
        startup = ("import server; "
                   "httpd = server.ThreadingHTTPServer(('127.0.0.1',8792), server.Handler); "
                   "print('READY', flush=True); httpd.serve_forever()")
        with subprocess.Popen([sys.executable, "-c", startup], cwd=folder,
                              env=dict(os.environ, EMPTY="1"), stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True) as process:
            try:
                if process.stdout.readline().strip() != "READY":
                    sys.exit("Could not start temporary Orbit on port 8792.")
                run()
            finally:
                process.terminate()
                process.wait()
