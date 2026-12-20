import unittest
import os
from pathlib import Path
from unittest.mock import Mock, patch

from draftkings_session import ConfigurationError, checked_url, login, main


class URLTests(unittest.TestCase):
    def test_accepts_draftkings_https(self):
        url = "https://myaccount.draftkings.com/auth/login"
        self.assertEqual(checked_url(url), url)

    def test_rejects_untrusted_or_insecure_urls(self):
        for url in (
            "http://myaccount.draftkings.com/auth/login",
            "https://draftkings.com.attacker.example/",
            "https://notdraftkings.com/",
            "https://user:password@draftkings.com/",
            "https://draftkings.com:444/",
            "//draftkings.com/",
        ):
            with self.subTest(url=url), self.assertRaises(ConfigurationError):
                checked_url(url)


class LoginTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    @patch("draftkings_session.wait_for")
    def test_fills_and_submits_only_login_form(self, wait):
        url = "https://myaccount.draftkings.com/auth/login"
        driver = Mock(current_url=url)
        username, password, submit = Mock(), Mock(), Mock()
        wait.side_effect = [username, password, submit]

        login(driver, "test-user", "test-password", url, 30)

        driver.get.assert_called_once_with(url)
        username.send_keys.assert_called_once_with("test-user")
        password.send_keys.assert_called_once_with("test-password")
        submit.click.assert_called_once_with()
        driver.get_cookies.assert_not_called()
        driver.execute_script.assert_not_called()

    @patch.dict(os.environ, {}, clear=True)
    @patch("draftkings_session.wait_for")
    def test_does_not_enter_credentials_after_untrusted_redirect(self, wait):
        driver = Mock(current_url="https://example.org/login")
        with self.assertRaises(ConfigurationError):
            login(driver, "test-user", "test-password",
                  "https://myaccount.draftkings.com/auth/login", 30)
        wait.return_value.send_keys.assert_not_called()

    @patch.dict(os.environ, {"DK_USERNAME": "test-user", "DK_PASSWORD": "test-password"}, clear=True)
    @patch("sys.argv", ["draftkings_session.py"])
    @patch("dotenv.load_dotenv")
    @patch("selenium.webdriver.chrome.service.Service")
    @patch("selenium.webdriver.Chrome")
    @patch("draftkings_session.wait_for")
    @patch("builtins.input", return_value="")
    def test_credentials_only_configuration_keeps_browser_open_until_enter(self, prompt, wait, chrome, service, dotenv):
        driver = chrome.return_value.__enter__.return_value
        driver.current_url = "https://myaccount.draftkings.com/auth/login"

        def inspect_browser_before_close(_):
            chrome.return_value.__exit__.assert_not_called()
            return ""

        prompt.side_effect = inspect_browser_before_close
        main()

        driver.get.assert_called_once_with("https://myaccount.draftkings.com/auth/login")
        driver.get_cookies.assert_not_called()
        driver.execute_script.assert_not_called()
        prompt.assert_called_once()
        chrome.return_value.__exit__.assert_called_once()

    @patch.dict(os.environ, {"DK_USERNAME": "test-user", "DK_PASSWORD": "test-password"}, clear=True)
    @patch("sys.argv", ["draftkings_session.py", "--capture-mybets", "--capture-seconds", "2"])
    @patch("dotenv.load_dotenv")
    @patch("selenium.webdriver.chrome.service.Service")
    @patch("selenium.webdriver.Chrome")
    @patch("draftkings_session.login")
    @patch("mybets_capture.capture_mybets")
    @patch("builtins.input")
    def test_capture_waits_for_user_to_finish_login(self, prompt, capture, login_mock, chrome, service, dotenv):
        driver = chrome.return_value.__enter__.return_value
        driver.current_url = "https://sportsbook.draftkings.com/"

        def confirm_login(message):
            login_mock.assert_called_once()
            if "Complete login" in message:
                capture.assert_not_called()
            return ""

        prompt.side_effect = confirm_login
        main()
        capture.assert_called_once_with(driver, Path("captures"), 2)
        self.assertEqual(prompt.call_count, 2)


if __name__ == "__main__":
    unittest.main()

