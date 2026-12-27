import unittest
from types import SimpleNamespace
from desktop_accessibility import WindowsAccessibility, AccessibilityError
class Rect:
    left,top,right,bottom=10,20,210,60
class Control:
    def __init__(self,kind="Edit",password=False):
        self.element_info=SimpleNamespace(name="Search",control_type=kind,runtime_id=(1,2),enabled=True,visible=True,is_password=password)
        self.clicked=False; self.typed=None
    def rectangle(self): return Rect()
    def click_input(self): self.clicked=True
    def set_focus(self): pass
    def type_keys(self,text,**kwargs): self.typed=text
class Window:
    def __init__(self,c): self.c=c; self.title="Browser"
    def is_visible(self): return True
    def window_text(self): return self.title
    def descendants(self): return [self.c]
class Backend:
    def __init__(self,w): self.w=w
    def get_active(self): return self.w
class Tests(unittest.TestCase):
    def setUp(self):
        self.c=Control(); self.w=Window(self.c); self.u=WindowsAccessibility(Backend(self.w))
    def test_named_click(self):
        e=self.u.list_controls()["elements"][0]; self.u.click(e["id"]); self.assertTrue(self.c.clicked)
    def test_edit_text(self):
        e=self.u.list_controls()["elements"][0]; self.u.type_text(e["id"],"hello"); self.assertEqual(self.c.typed,"hello")
    def test_password_blocked(self):
        self.c.element_info.is_password=True; e=self.u.list_controls()["elements"][0]
        with self.assertRaises(AccessibilityError): self.u.type_text(e["id"],"secret")
        self.assertIsNone(self.c.typed)
    def test_ids_expire_after_action(self):
        e=self.u.list_controls()["elements"][0]; self.u.click(e["id"])
        with self.assertRaises(AccessibilityError): self.u.click(e["id"])
    def test_window_change_blocked(self):
        e=self.u.list_controls()["elements"][0]; self.w.title="Other"
        with self.assertRaises(AccessibilityError): self.u.click(e["id"])
    def test_consequential_named_control_requires_approval(self):
        self.c.element_info.name="Send"
        self.u=WindowsAccessibility(Backend(self.w))
        e=self.u.list_controls()["elements"][0]
        with self.assertRaises(PermissionError): self.u.click(e["id"])
        self.assertFalse(self.c.clicked)
    def test_approved_consequential_named_control_can_be_clicked(self):
        self.c.element_info.name="Send"
        self.u=WindowsAccessibility(Backend(self.w),approval_callback=lambda action,details: True)
        e=self.u.list_controls()["elements"][0]
        self.u.click(e["id"])
        self.assertTrue(self.c.clicked)
    def test_non_edit_type_blocked(self):
        self.c.element_info.control_type="Button"; e=self.u.list_controls()["elements"][0]
        with self.assertRaises(AccessibilityError): self.u.type_text(e["id"],"hello")
    def _first(self): return self.u.list_controls()["elements"][0]
    def test_key_syntax_is_typed_literally(self):
        # "{ENTER}", "~" and "%{F4}" must never press keys through type_keys.
        e=self._first(); self.u.type_text(e["id"],"a{ENTER}~%{F4}^(x)+b")
        self.assertEqual(self.c.typed,"a{{}ENTER{}}{~}{%}{{}F4{}}{^}{(}x{)}{+}b")
    def test_control_characters_rejected(self):
        for text in ("line1\nline2","tab\there"):
            with self.subTest(text=text):
                e=self._first()
                with self.assertRaises(ValueError): self.u.type_text(e["id"],text)
        self.assertIsNone(self.c.typed)
    def test_real_uia_password_flag_is_read(self):
        # pywinauto has no is_password; the flag lives on the COM element.
        del self.c.element_info.is_password
        self.c.element_info.element=SimpleNamespace(CurrentIsPassword=True)
        e=self._first()
        self.assertTrue(e["password"])
        with self.assertRaises(AccessibilityError): self.u.type_text(e["id"],"secret")
        self.assertIsNone(self.c.typed)
    def test_uia_flag_unreadable_fails_closed(self):
        class Broken:
            @property
            def CurrentIsPassword(self): raise OSError("COM error")
        del self.c.element_info.is_password
        self.c.element_info.element=Broken()
        self.assertTrue(self._first()["password"])
    def test_uia_flag_false_allows_typing(self):
        del self.c.element_info.is_password
        self.c.element_info.element=SimpleNamespace(CurrentIsPassword=False)
        e=self._first(); self.u.type_text(e["id"],"hello"); self.assertEqual(self.c.typed,"hello")
    def test_secret_named_edit_field_blocked_but_button_allowed(self):
        self.c.element_info.name="Enter your PIN"
        self.assertTrue(self._first()["password"])
        self.c.element_info.control_type="Button"; self.c.element_info.name="Forgot password"
        self.assertFalse(self._first()["password"])
    def test_typing_into_terminal_requires_approval(self):
        self.w.title="Windows PowerShell"
        e=self._first()
        with self.assertRaises(PermissionError): self.u.type_text(e["id"],"dir")
        self.assertIsNone(self.c.typed)
        self.u=WindowsAccessibility(Backend(self.w),approval_callback=lambda a,d: True)
        e=self._first(); self.u.type_text(e["id"],"dir"); self.assertEqual(self.c.typed,"dir")
if __name__=="__main__": unittest.main()
