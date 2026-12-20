"""Log in to DraftKings and optionally inspect My Bets network responses."""

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit


class ConfigurationError(ValueError):
    pass


def required(name):
    value = os.environ.get(name, "")
    if not value.strip():
        raise ConfigurationError("Set {} in your environment or .env file.".format(name))
    return value


def checked_url(value):
    """Keep credentials on DraftKings HTTPS hosts."""
    parsed = urlsplit(value)
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or not (host == "draftkings.com" or host.endswith(".draftkings.com"))
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None, 443)
    ):
        raise ConfigurationError("URLs must use HTTPS on a draftkings.com host, port 443.")
    return value


def timeout_value(name, default):
    value = float(os.environ.get(name, default))
    if not 0 < value <= 3600:
        raise ConfigurationError("{} must be between 0 and 3600 seconds.".format(name))
    return value


def visible_element(driver, selector):
    from selenium.common.exceptions import StaleElementReferenceException
    from selenium.webdriver.common.by import By

    for element in driver.find_elements(By.CSS_SELECTOR, selector):
        try:
            if element.is_displayed() and element.is_enabled():
                return element
        except StaleElementReferenceException:
            continue
    return False


def wait_for(driver, selector, timeout):
    from selenium.webdriver.support.ui import WebDriverWait

    return WebDriverWait(driver, timeout).until(lambda d: visible_element(d, selector))


def login(driver, username, password, login_url, timeout):
    driver.get(login_url)
    user_field = wait_for(
        driver,
        os.getenv("DK_USERNAME_SELECTOR") or
        'input[autocomplete="username"], input[type="email"], input[name="username"]',
        timeout,
    )
    checked_url(driver.current_url)
    user_field.clear()
    user_field.send_keys(username)
    next_selector = os.getenv("DK_USERNAME_SUBMIT_SELECTOR")
    if next_selector:
        wait_for(driver, next_selector, timeout).click()
    password_field = wait_for(
        driver, os.getenv("DK_PASSWORD_SELECTOR") or 'input[type="password"]', timeout
    )
    checked_url(driver.current_url)
    password_field.clear()
    password_field.send_keys(password)
    wait_for(driver, os.getenv("DK_SUBMIT_SELECTOR") or 'button[type="submit"]', timeout).click()
    print("Login form submitted. Check Chrome for the result and complete any verification.")


def main():
    from dotenv import load_dotenv
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-mybets", action="store_true",
                        help="After login, open My Bets and save browser JSON responses.")
    parser.add_argument("--capture-seconds", type=int, default=60,
                        help="Capture duration after navigation (1–3600 seconds; default: 60).")
    parser.add_argument("--capture-dir", type=Path, default=Path("captures"),
                        help="Parent directory for private capture files (default: captures).")
    args = parser.parse_args()
    if not 1 <= args.capture_seconds <= 3600:
        parser.error("--capture-seconds must be between 1 and 3600")
    load_dotenv(Path(__file__).with_name(".env"), override=False)
    username, password = required("DK_USERNAME"), required("DK_PASSWORD")
    login_url = "https://myaccount.draftkings.com/auth/login"
    timeout = timeout_value("DK_TIMEOUT", "30")
    options = webdriver.ChromeOptions()
    if args.capture_mybets:
        options.set_capability("goog:loggingPrefs", {"performance": "ALL"})
        options.page_load_strategy = "eager"
    if os.getenv("DK_HEADLESS", "false").lower() in ("true", "1", "yes"):
        options.add_argument("--headless=new")
    options.add_experimental_option("prefs", {
        "credentials_enable_service": False,
        "profile.password_manager_enabled": False,
    })
    driver_path = os.getenv("DK_CHROMEDRIVER")
    service = Service(executable_path=driver_path) if driver_path else Service()
    with webdriver.Chrome(service=service, options=options) as driver:
        driver.set_page_load_timeout(timeout)
        login(driver, username, password, login_url, timeout)
        try:
            if args.capture_mybets:
                from mybets_capture import capture_mybets

                input("Complete login/verification in Chrome, then press Enter to open My Bets: ")
                checked_url(driver.current_url)
                capture_mybets(driver, args.capture_dir, args.capture_seconds)
            input("Press Enter here when you are ready to close Chrome: ")
        except EOFError:
            print("No interactive terminal available; closing Chrome.")


def run_cli():
    try:
        from selenium.common.exceptions import TimeoutException, WebDriverException
    except ImportError:
        print("Install dependencies: .venv/bin/python -m pip install -r requirements.txt", file=sys.stderr)
        return 1
    try:
        main()
    except (ConfigurationError, RuntimeError) as error:
        print("Error: {}".format(error), file=sys.stderr)
        return 1
    except TimeoutException:
        print("Timed out. Check the CSS selectors and finish verification in Chrome.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nClosing Chrome.")
        return 130
    except (WebDriverException, OSError, ValueError) as error:
        # Library exception messages can contain URLs, tokens, or page details.
        print("Operation failed ({}). Check configuration, Chrome, and connectivity.".format(
            type(error).__name__
        ), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run_cli())
