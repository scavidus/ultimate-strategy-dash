"""The offer of a newer version. Nothing in here goes online."""
import unittest
from unittest import mock

from tests.test_ui import has_display
from tools.testscreen import corner
from usd import __version__, update
from usd.config import Config


def said(version):
    return lambda: f'"""Doc."""\n\n# note\n__version__ = "{version}"\n'


class TestNewer(unittest.TestCase):
    def test_a_higher_version_is_offered(self):
        for there in ("8.26.4", "8.27.0", "9.0.0", "8.100.0"):
            self.assertEqual(update.newer(said(there), "8.26.3"), there)

    def test_compared_as_numbers_not_as_text(self):
        self.assertEqual(update.newer(said("8.10.0"), "8.9.0"), "8.10.0")
        self.assertEqual(update.newer(said("8.9.0"), "8.10.0"), "")

    def test_the_same_or_an_older_one_is_not(self):
        for there in ("8.26.3", "8.26.2", "7.99.99"):
            self.assertEqual(update.newer(said(there), "8.26.3"), "")

    def test_no_connection_or_nonsense_is_no_news(self):
        def offline():
            raise OSError("no network")
        self.assertEqual(update.newer(offline, "8.26.3"), "")
        for text in ("", "<html>sign in to the wifi</html>",
                     '__version__ = "9.0"', '__version__ = "9.0.0/../x"'):
            self.assertEqual(update.newer(lambda: text, "8.26.3"), "", text)

    def test_this_versions_own_file_can_be_read(self):
        with open(update.__file__.replace("update.py", "__init__.py"),
                  encoding="utf-8") as fh:
            self.assertEqual(".".join(map(str, update.version_in(fh.read()))),
                             __version__)

    def test_the_check_answers_off_the_windows_thread(self):
        check = update.Check(lambda: "9.0.0")
        check._thread.join(5)
        self.assertTrue(check.done)
        self.assertEqual(check.found, "9.0.0")


@unittest.skipUnless(has_display(), "needs a display")
class TestTheOffer(unittest.TestCase):
    def setUp(self):
        from usd.ui import Overlay
        self.app = Overlay(Config(log_races=False, window_w=1024, window_h=600),
                           autostart=False)
        self.app.geometry("1024x600" + corner())
        self.app._blank("no telemetry - is the game in a session?")
        self.app.update()

    def tearDown(self):
        self.app.engine.close()
        self.app.destroy()

    def offer(self, version="99.0.0"):
        self.app.watch_for_update(mock.Mock(done=True, found=version))
        self.app.update()

    def test_nothing_newer_shows_nothing(self):
        self.offer("")
        self.assertFalse(self.app.offer.winfo_ismapped())

    def test_it_names_both_versions_and_moves_nothing(self):
        before = self.app.lbl_wait.winfo_rooty()
        self.offer()
        self.assertTrue(self.app.offer.winfo_ismapped())
        for v in ("99.0.0", __version__):
            self.assertIn(v, self.app.lbl_offer.cget("text"))
        self.assertEqual(self.app.lbl_wait.winfo_rooty(), before)

    def test_it_stays_clear_of_the_waiting_words(self):
        self.app._blank("waiting for energy per lap, your lap time")
        self.offer()
        pills = self.app.wait_pills
        self.assertLess(pills.winfo_rooty() + pills.winfo_height(),
                        self.app.offer.winfo_rooty())

    def test_never_over_the_plan(self):
        self.offer()
        self.app._show_live(True)
        self.app.update()
        self.assertFalse(self.app.offer.winfo_viewable())

    def test_start_with_and_the_finish_lie_over_it(self):
        order = self.app.wait_card.winfo_children()
        self.assertLess(order.index(self.app.offer), order.index(self.app.finish))

    def test_not_now_takes_it_away(self):
        self.offer()
        self.app.offer_no.event_generate("<Button-1>")
        self.app.update()
        self.assertFalse(self.app.offer.winfo_ismapped())

    def test_download_opens_that_version_and_says_what_to_do(self):
        self.offer()
        with mock.patch("usd.ui.webbrowser.open", return_value=True) as opened:
            self.app.offer_yes.event_generate("<Button-1>")
            self.app.update()
        opened.assert_called_once_with(
            "https://github.com/scavidus/ultimate-strategy-dash/archive/refs/"
            "tags/v99.0.0.zip")
        self.assertIn("COPY", self.app.lbl_offer.cget("text"))
        self.assertFalse(self.app.offer_pills.winfo_ismapped())

    def test_no_browser_says_where_to_get_it(self):
        self.offer()
        with mock.patch("usd.ui.webbrowser.open", return_value=False):
            self.app.offer_yes.event_generate("<Button-1>")
        self.assertIn("GITHUB.COM", self.app.lbl_offer.cget("text"))


class TestWhenItLooks(unittest.TestCase):
    def looked(self, **kw):
        from usd import ui
        with mock.patch.object(ui, "Overlay") as made, \
                mock.patch.object(ui, "displays", return_value=[]), \
                mock.patch.object(ui, "own_taskbar_button"), \
                mock.patch.object(ui.update, "Check") as check:
            app = made.return_value
            app.fullscreen = False
            app.win_w, app.win_h = 905, 509
            app.winfo_reqwidth.return_value = 800
            app.winfo_reqheight.return_value = 500
            ui.run_window(Config(window_w=905, window_h=509, **kw))
        return check.called

    def test_on_opening_unless_switched_off_or_practising(self):
        self.assertTrue(self.looked())
        self.assertFalse(self.looked(check_updates=False))
        self.assertFalse(self.looked(source="sim"))


if __name__ == "__main__":
    unittest.main()
