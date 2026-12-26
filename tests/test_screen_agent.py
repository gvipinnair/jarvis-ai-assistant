"""The screen agent loops until done and never slips past a confirmation."""
import asyncio
import unittest

from google.genai import types

from jarvis_core.approval import ConfirmationGate
from screen_agent import ScreenAgent

BUTTON = {"name": "Send", "kind": "Button", "rect": (900, 900, 1000, 950), "password": False}
SECRET = {"name": "Password", "kind": "Edit", "rect": (0, 0, 100, 50), "password": True}


class FakeModels:
    def __init__(self, script):
        self.script, self.seen = list(script), []

    async def generate_content(self, model, contents, config):
        self.seen.append((model, sum(1 for c in contents for p in c.parts if p.inline_data)))
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        part = types.Part(function_call=types.FunctionCall(name=step[0], args=step[1]))
        content = types.Content(role="model", parts=[part])
        return types.GenerateContentResponse(candidates=[types.Candidate(content=content)])


def run(script, gate=None, models="a,b"):
    fake, done = FakeModels(script), []

    async def perform(name, args):
        if gate and args.get("consequential"):
            gate.authorize("click_consequential", args)
        done.append((name, args))
        return "ok"

    client = type("C", (), {"aio": type("A", (), {"models": fake})()})()
    agent = ScreenAgent(client, perform, lambda: b"jpg", lambda: [dict(BUTTON), dict(SECRET)],
                        lambda: (1000, 1000), models=models, settle=0)
    return asyncio.run(agent.run("do it")), done, fake


class ScreenAgentTests(unittest.TestCase):
    def test_acts_checks_and_finishes_with_one_screenshot_in_context(self):
        outcome, done, fake = run([("open_app", {"app": "chrome"}), ("hotkey", {"keys": ["ctrl", "t"]}),
                                   ("finish", {"success": True, "summary": "opened"})])
        self.assertEqual((outcome.kind, outcome.message), ("done", "opened"))
        self.assertEqual([d[0] for d in done], ["open_app", "hotkey"])
        self.assertEqual([images for _, images in fake.seen], [1, 1, 1])

    def test_send_button_waits_for_a_spoken_yes(self):
        outcome, done, _ = run([("click_element", {"id": 1})], gate=ConfirmationGate())
        self.assertEqual(outcome.kind, "confirm")
        self.assertEqual(outcome.call[0], "click_screen")
        self.assertTrue(outcome.call[1]["consequential"])
        self.assertEqual(done, [])

    def test_coordinate_click_on_send_is_also_risky_and_passwords_are_refused(self):
        outcome, done, _ = run([("type_text", {"element_id": 2, "text": "x"}),
                                ("click_screen", {"x": 950, "y": 925}),
                                ("ask_user", {"question": "which?"})])
        self.assertEqual(outcome.kind, "ask")
        self.assertEqual(done, [("click_screen", {"x": 950, "y": 925, "consequential": True})])

    def test_uses_the_next_model_when_one_fails(self):
        outcome, _, fake = run([RuntimeError("429 quota"), ("finish", {"success": False, "summary": "no"})])
        self.assertEqual(outcome.kind, "failed")
        self.assertEqual([model for model, _ in fake.seen], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
