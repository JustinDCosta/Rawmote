"""Stands in for the model services on the internet."""

import json

import httpx

NUMBER = "4821"  # what the picture check shows, see the `models` fixture


class FakeModels:
    """A chat-completions endpoint for any host. What each model does is up to the test."""

    def __init__(self) -> None:
        self.models = {"blind": "text", "seeing": "pictures"}
        self.verdict = '{"status": "working", "seen": "Steam at 62 %"}'
        self.key = "good"
        self.open_list = False  # some show their models to anybody and check the key later
        self.asked: list[dict] = []
        self.addresses: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.addresses.append(str(request.url))
        wrong = self.key and request.headers.get("authorization") != f"Bearer {self.key}"
        if wrong and not (self.open_list and request.method == "GET"):
            return httpx.Response(401, json={"error": {"message": "bad key"}})
        if request.method == "GET":
            return httpx.Response(200, json={"data": [entry if isinstance(entry, dict) else {"id": entry} for entry in self.listed()]})
        body = json.loads(request.content)
        self.asked.append(body)
        skill = self.models.get(body["model"], "missing")
        if skill in ("missing", "broken"):
            return httpx.Response(404 if skill == "missing" else 502, json={"error": {"message": f"{body['model']} is {skill}"}})
        if skill == "busy":
            return httpx.Response(429, json={"error": {"message": "slow down"}})
        content = body["messages"][-1]["content"]
        if isinstance(content, list):
            if skill == "text":
                return httpx.Response(400, json={"error": {"message": "content must be a string"}})
            if "Which number" in content[0]["text"]:
                return self.reply(json.dumps({"number": NUMBER if skill == "pictures" else "1234"}))
        return self.reply(self.verdict)

    def listed(self) -> list:
        return list(self.models)

    @staticmethod
    def reply(text: str) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": text}}]})
