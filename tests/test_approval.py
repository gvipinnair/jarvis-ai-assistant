"""Spoken confirmation and retry limits."""
import unittest

from jarvis_core.approval import ConfirmationGate, ConfirmationRequired
from jarvis_core.guard import ActionBudget


def ask(gate):
    with unittest.TestCase().assertRaises(ConfirmationRequired):
        gate.authorize("press_enter", {"window": "WhatsApp"})
    gate.bind_call("press_key", {"key": "enter"})


class ConfirmationGateTests(unittest.TestCase):
    def test_yes_after_the_question_allows_the_action_once(self):
        for answer in ("Yes.", "ശരി", "ஆமா", "Aama, anuppu.", "ஆமா அனுப்பு", "yes send it"):
            with self.subTest(answer=answer):
                gate = ConfirmationGate()
                ask(gate)
                gate.turn_complete()
                gate.heard(answer)
                self.assertEqual(gate.approve_pending(), ("press_key", {"key": "enter"}))
                self.assertTrue(gate.authorize("press_enter", {"window": "WhatsApp"}))
                with self.assertRaises(ConfirmationRequired):
                    gate.authorize("press_enter", {"window": "WhatsApp"})

    def test_no_silence_other_speech_and_early_yes_do_not_approve(self):
        for before, after in (("yes", ""), ("", "no"), ("", "yes but change it"), ("", "aama venda"), ("", "வேண்டாம்"), ("", "")):
            with self.subTest(before=before, after=after):
                gate = ConfirmationGate()
                ask(gate)
                gate.heard(before)
                gate.turn_complete()
                gate.heard(after)
                with self.assertRaises(PermissionError):
                    gate.approve_pending()

    def test_button_approves_without_speech_and_updates_the_panel(self):
        shown = []
        gate = ConfirmationGate()
        gate.on_change = shown.append
        ask(gate)
        self.assertIn("press enter", shown[-1])
        gate.press_yes()
        self.assertEqual(gate.approve_pending(), ("press_key", {"key": "enter"}))
        self.assertEqual(shown[-1], "")
        self.assertFalse(gate.pending)

    def test_confirmation_expires(self):
        now = [0.0]
        gate = ConfirmationGate(clock=lambda: now[0])
        ask(gate)
        gate.turn_complete()
        gate.heard("yes")
        now[0] = 500.0
        with self.assertRaises(PermissionError):
            gate.approve_pending()


class ActionBudgetTests(unittest.TestCase):
    def test_repeats_and_total_are_bounded(self):
        budget = ActionBudget(max_actions=5, max_repeats=2)
        budget.spend("click_screen", {"x": 1})
        budget.spend("click_screen", {"x": 1})
        with self.assertRaises(RuntimeError):
            budget.spend("click_screen", {"x": 1})
        budget.reset()
        for i in range(5):
            budget.spend("click_screen", {"x": i})
        with self.assertRaises(RuntimeError):
            budget.spend("click_screen", {"x": 9})


if __name__ == "__main__":
    unittest.main()
