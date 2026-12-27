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
if __name__=="__main__": unittest.main()
