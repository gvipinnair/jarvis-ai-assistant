"""Every tool the voice model can call must have a safety level and a handler.

realtime_voice_engine.py needs Windows audio libraries, so it is read as text here.
A tool without a policy level is blocked at run time; a declared tool without a
handler answers "Unknown tool". Both are silent failures, so catch them in CI.
"""
import re
import unittest
from pathlib import Path

from jarvis_core.policy import ActionLevel, AutonomyPolicy

SOURCE = (Path(__file__).resolve().parent.parent / "realtime_voice_engine.py").read_text(encoding="utf-8")


def _between(start: str, end: str) -> str:
    first = SOURCE.index(start)
    return SOURCE[first:SOURCE.index(end, first)]


DECLARED = re.findall(r'\{"name": "(\w+)"', _between("function_declarations = [", "async def show_screen"))
HANDLED = set(re.findall(r'function_name == "(\w+)"', SOURCE[SOURCE.index("async def execute_tool"):]))
DESKTOP = set(re.findall(r'"(\w+)"', _between("desktop_actions = {", "async def run_tool")))


class ToolConsistencyTests(unittest.TestCase):
    def test_declarations_were_found(self):
        self.assertGreater(len(DECLARED), 30)
        self.assertEqual(len(DECLARED), len(set(DECLARED)), "duplicate tool declaration")

    def test_every_declared_tool_has_a_policy_level(self):
        missing = [n for n in DECLARED if n != "confirm_pending_action" and AutonomyPolicy.level_for(n) is ActionLevel.BLOCKED]
        self.assertEqual(missing, [])

    def test_every_declared_tool_has_a_handler(self):
        # confirm_pending_action is resolved in run_tool before execute_tool.
        missing = [n for n in DECLARED if n != "confirm_pending_action" and n not in HANDLED]
        self.assertEqual(missing, [])

    def test_every_handler_is_declared(self):
        self.assertEqual(sorted(HANDLED - set(DECLARED)), [])

    def test_desktop_actions_are_declared_tools(self):
        self.assertEqual(sorted(DESKTOP - set(DECLARED)), [])


if __name__ == "__main__":
    unittest.main()
