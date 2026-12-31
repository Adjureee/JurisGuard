"""Keyboard focus in stacked dialogs, using synthetic dialogs only.

With Vite running: python tests/frontend/modal_focus_browser.py http://127.0.0.1:5173
"""
import sys

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5173"
HARNESS = """async () => {
  const load = async (path) => { const loaded = await import(path); return loaded.default ?? loaded; };
  const source = await (await fetch('/src/components/modals/ModalPortal.tsx')).text();
  const dep = (name) => source.match(new RegExp(`from "([^"]*/${name}\\\\.js[^"]*)"`))[1];
  const React = await load(dep('react'));
  const ReactDOM = await load(dep('react').replace('/react.js', '/react-dom_client.js'));
  const ModalPortal = await load('/src/components/modals/ModalPortal.tsx');
  const { ConfirmationProvider, useConfirmation } = await import('/src/components/ConfirmationProvider.tsx');
  const e = React.createElement;
  const dialog = (name, fields, extra) => e(ModalPortal, null, e('div', { className: 'jurisguard-modal-overlay' },
    ...fields.map((field) => e('input', { key: field, id: `${name}-${field}` })), extra));
  function App() {
    const [upper, setUpper] = React.useState(false);
    const confirm = useConfirmation();
    window.openUpper = () => setUpper(true);
    window.closeUpper = () => setUpper(false);
    window.ask = () => { void confirm({ title: 'Synthetic', message: 'Synthetic', confirmLabel: 'Continue' }); };
    return e(React.Fragment, null, dialog('lower', ['one', 'two', 'three']), upper && dialog('upper', ['one', 'two', 'three']));
  }
  document.body.innerHTML = '<div id="harness"></div>';
  ReactDOM.createRoot(document.getElementById('harness')).render(e(ConfirmationProvider, null, e(App)));
}"""


def tab(page, key="Tab", times=1):
    seen = []
    for _ in range(times):
        page.keyboard.press(key)
        seen.append(page.evaluate("document.activeElement.id || document.activeElement.textContent.trim()"))
    return seen


def check(name, actual, expected):
    print("PASS" if actual == expected else "FAIL", name, actual, "" if actual == expected else f"expected {expected}")
    return actual == expected


with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page()
    page.route("**/api/**", lambda route: route.fulfill(status=401, json={"detail": "synthetic"}))
    page.goto(BASE + "/login")
    page.evaluate(HARNESS)
    page.wait_for_selector("#lower-one")
    results = [check("one dialog wraps", tab(page, times=4), ["lower-one", "lower-two", "lower-three", "lower-one"])]
    page.evaluate("openUpper()")
    page.wait_for_selector("#upper-one")
    results += [
        check("upper dialog moves forward and wraps", tab(page, times=4), ["upper-one", "upper-two", "upper-three", "upper-one"]),
        check("upper dialog moves back", tab(page, "Shift+Tab", 2), ["upper-three", "upper-two"]),
    ]
    page.evaluate("ask()")
    page.wait_for_selector("dialog[open]")
    # Chromium moves through the page's own confirmation and may pass the dialog element itself.
    seen = tab(page, times=6)
    results.append(check("confirmation reaches its confirm button", "Continue" in seen, True))
    results.append(check("confirmation keeps focus out of the dialogs", [item for item in seen if item.startswith(("upper", "lower"))], []))
    page.keyboard.press("Escape")
    page.wait_for_selector("dialog[open]", state="hidden")
    page.evaluate("closeUpper()")
    page.wait_for_selector("#upper-one", state="detached")
    page.focus("#lower-one")
    results.append(check("lower dialog works again", tab(page, times=3), ["lower-two", "lower-three", "lower-one"]))
    browser.close()
sys.exit(0 if all(results) else 1)
