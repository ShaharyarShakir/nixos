import asyncio, sys, unittest
from unittest import mock

from textual.widgets import OptionList

from quickemu_tui.app import Picker, QuickemuTUI
from quickemu_tui.jobs import parse_output


class Output(unittest.TestCase):
    def test_progress_and_messages(self):
        self.assertEqual(parse_output("#####            45.2%"), (45.2, ""))
        self.assertEqual(parse_output("    (12.34/100%)"), (12.34, ""))
        self.assertEqual(parse_output("#=#=-  #"), (None, ""))
        self.assertEqual(parse_output("- URL: https://x/a%20b.iso"), (None, "- URL: https://x/a%20b.iso"))


class App(unittest.IsolatedAsyncioTestCase):
    async def test_long_list_scrolls_inside_its_popup(self):
        app = QuickemuTUI()
        async with app.run_test(size=(80, 24)) as pilot:
            app.push_screen(Picker("pick", [(f"item {i}", i) for i in range(80)]))
            await pilot.pause()
            for _ in range(60):
                await pilot.press("down")
            lst, box = app.screen.query_one(OptionList), app.screen.query_one(".box")
            self.assertLess(lst.region.bottom, box.region.bottom)  # nothing is cut off
            row = lst.highlighted - lst.scroll_y
            self.assertTrue(0 <= row < lst.region.height, "highlight is out of view")

    async def test_prefix_matches_come_first_and_keys_fit(self):
        app = QuickemuTUI()
        async with app.run_test(size=(80, 24)) as pilot:
            app.push_screen(Picker("pick", [("Edubuntu", 1), ("Ubuntu", 2)]))
            await pilot.pause()
            await pilot.press(*"ubuntu")
            self.assertEqual(str(app.screen.query_one(OptionList).get_option_at_index(0).prompt), "Ubuntu")
            await pilot.press("escape")
            shown = [k for k in app.screen.query("FooterKey")]
            self.assertTrue(all(k.region.right <= 80 for k in shown), "a key is cut off")

    async def test_pressing_new_again_while_the_list_loads(self):
        async def slow(app):
            await asyncio.sleep(1)
            app.catalog = [{"OS": "alpine", "Display Name": "Alpine", "Release": "v1", "Option": ""}]

        with mock.patch.object(QuickemuTUI, "load_catalog", slow):
            app = QuickemuTUI()
            async with app.run_test() as pilot:
                await pilot.press("n")
                await pilot.pause(0.2)
                await pilot.press("n")
                await pilot.pause(2)
                self.assertIsInstance(app.screen, Picker)
                self.assertEqual(len(app.screen_stack), 2)  # one popup, not two

    async def test_narrow_terminal_hides_the_details(self):
        for width, shown in ((80, False), (120, True)):
            app = QuickemuTUI()
            async with app.run_test(size=(width, 30)) as pilot:
                await pilot.pause()
                self.assertEqual(app.query_one("#side").display, shown, width)

    async def finish(self, app, pilot):
        for _ in range(100):
            if not app.jobs:
                break
            await pilot.pause(0.1)
        self.assertFalse(app.jobs)

    async def test_job_runs_inside_the_app(self):
        app, done = QuickemuTUI(), []
        async with app.run_test() as pilot:
            script = "import sys; print(sys.stdin.read()); print('##  50.0%', end='\\r')"
            app.start_job("a", "job", [sys.executable, "-c", script], "hello", lambda: done.append(1))
            await self.finish(app, pilot)
            self.assertEqual(done, [1])
            self.assertFalse(app.query(".job"))

    async def test_cancel_stops_the_job(self):
        app, done = QuickemuTUI(), []
        async with app.run_test() as pilot:
            app.start_job("a", "job", [sys.executable, "-c", "import time; time.sleep(60)"], done=lambda: done.append(1))
            await pilot.pause(0.3)
            app.jobs["a"].stop()
            await self.finish(app, pilot)
            self.assertEqual(done, [])
