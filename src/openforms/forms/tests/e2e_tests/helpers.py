import json
import re
import time
from contextlib import contextmanager
from unittest import skipIf

from playwright.async_api import Locator, Page, expect

from openforms.tests.e2e.base import BROWSER
from openforms.typing import JSONValue


@contextmanager
def phase(desc: str):
    yield


async def drag_and_drop_component(page: Page, component: str, nth: int | None = None):
    draggable_button = page.get_by_role("button", name=component, exact=True)
    if nth is not None:
        draggable_button = draggable_button.locator(f"nth={nth}")

    await draggable_button.hover()
    await page.mouse.down()
    # This is added to make it work for when there is already a component in the container.
    # Idea taken from: https://playwright.dev/python/docs/input#dragging-manually
    # It says:
    # "If your page relies on the dragover event being dispatched, you need at least two mouse moves to trigger it in
    # all browsers. To reliably issue the second mouse move, repeat your mouse.move() or locator.hover() twice."
    # ... but repeating the hover didn't work. Hence, the extra move.
    # await page.mouse.move(0, 0)

    drag_target = page.get_by_test_id("main-dropzone")
    await drag_target.scroll_into_view_if_needed()
    await drag_target.hover()
    await drag_target.hover()

    # move the pointer a bit to ensure we fire the dragover event - similar to the builder
    # patch with some requestAnimationFrame shenanigans
    target_box = await drag_target.bounding_box()
    assert target_box is not None
    target_center_x, target_center_y = (
        target_box["x"] + target_box["width"] / 2,
        -target_box["y"] + target_box["height"] / 2,
    )
    await page.mouse.move(target_center_x - 10, target_center_y - 10, steps=3)
    await page.mouse.up()


async def open_fieldset(page: Page, title: str) -> None:
    """
    Toggle a fieldset from collapsed to open state.

    :param page: The playwright page to find elements in.
    :param title: The heading/title of the fieldset displayed on the page, inside the
      summary element.
    """
    toggle_summary = page.get_by_role("heading", level=2, name=title)
    await toggle_summary.click()


async def open_component_options_modal(page: Page, label: str, exact: bool = False):
    """
    Find the component in the builder with the given label and click the edit icon
    to bring up the options modal.
    """
    # hover over component to bring up action icons
    await page.get_by_text(label, exact=exact).hover()
    await (
        page.get_by_role("button", name="Edit component")
        .filter(visible=True)
        .last.click()
    )
    # check that the modal is open now
    await expect(page.get_by_role("dialog")).to_be_visible()


async def click_modal_button(page: Page, button_text: str, **kwargs):
    modal = page.get_by_role("dialog")
    await modal.get_by_role("button", name=button_text, **kwargs).click()
    return modal


async def close_modal(page: Page, button_text: str, **kwargs):
    modal = await click_modal_button(page, button_text, **kwargs)
    await expect(modal).to_be_hidden()


skip_on_webtest = skipIf(
    BROWSER == "webkit", "Skip test on Webkit browser (because it is known to not work)"
)


def _raise_for_webkit():
    if BROWSER == "webkit":
        raise Exception(  # noqa: TRY002
            "This functionality does not work on Webkit with Playwright. Best is to "
            "conditionally skip the test with @skip_on_webtest."
        )


# Monaco renders asynchronously: the ``.monaco-editor`` node is visible as soon as it's
# mounted, but its view lines are rendered later. It only renders the lines inside the
# viewport, and the size can still change right after mount because of the automatic
# layout being used.
#
# This can lead to lost keyboard input before the editor is focused and ready.
# Interactions are threfore retried until the observable outcome is what we expect,
EDITOR_TIMEOUT = 10_000  # ms
EDITOR_ATTEMPT_TIMEOUT = 2_000  # ms
POLL_INTERVAL = 100  # ms


async def _read_editor_code(editor: Locator) -> str:
    code_in_editor = await editor.locator(".lines-content").text_content() or ""
    # monaco uses &nbsp; (= "\xa0") for indentation, which we need to strip out
    return code_in_editor.replace("\xa0", "")


async def _wait_for_json_in_editor(
    editor: Locator, expected_value: JSONValue, timeout: int
) -> tuple[bool, str, str]:
    """
    Poll the rendered editor content until it matches ``expected_value``.

    :param editor: The locator (`page.locator(".monaco-editor")`) pointing to the
      editor instance.
    :param expected_value: The code that should be entered in the editor. The parsed
      JSON is matched against this value.
    :param timeout: Timeout for the retries in miliseconds.
    :returns: a tuple of (matches, description of the last problem, last code read).
    """
    deadline = time.monotonic() + timeout / 1000
    while True:
        code = await _read_editor_code(editor)
        try:
            if json.loads(code) == expected_value:
                return True, "", code
            problem = "Code in editor is not equivalent"
        except json.JSONDecodeError:
            problem = "Code in editor is not valid JSON"
        if time.monotonic() >= deadline:
            return False, problem, code
        await editor.page.wait_for_timeout(POLL_INTERVAL)


async def _wait_for_editor_rendered(editor: Locator) -> None:
    await expect(editor).to_be_visible()
    # at least one view line must be rendered before the editor is usable
    await expect(editor.locator(".view-lines .view-line").first).to_be_attached()


async def enter_json_in_editor(
    page: Page, editor: Locator, expression: JSONValue
) -> None:
    """
    Put some JSON into a monaca-json-editor instance.

    The paste is retried until the editor displays the expected content, since input
    can get lost if the editor isn't fully initialized/focused yet.

    :param page: The playwright browser page.
    :param editor: The locator (`page.locator(".monaco-editor")`) pointing to the
      editor instance.
    :param expression: The JSON expression. Will be serialized to JSON before putting it
      in the input.
    """
    # copy-and-paste does work on Webkit, but I can't get selecting all editor content
    # and replacing it with the pasted content to work :(
    _raise_for_webkit()

    await _wait_for_editor_rendered(editor)
    code = json.dumps(expression)
    # put the code in the clipboard so we can do a paste event
    await page.evaluate("text => navigator.clipboard.writeText(text)", code)

    deadline = time.monotonic() + EDITOR_TIMEOUT / 1000
    while True:
        # click the editor to focus it, and make sure monaco considers itself focused
        # before sending keystrokes
        await editor.locator(".view-lines").click()
        try:
            await expect(editor).to_have_class(
                re.compile(r"\bfocused\b"), timeout=EDITOR_ATTEMPT_TIMEOUT
            )
        except AssertionError:
            if time.monotonic() >= deadline:
                raise
            continue

        # select all and replace with paste - this is idempotent, so safe to retry
        await page.keyboard.press("ControlOrMeta+KeyA")
        await page.keyboard.press("ControlOrMeta+KeyV")

        ok, problem, last_code = await _wait_for_json_in_editor(
            editor, expression, timeout=EDITOR_ATTEMPT_TIMEOUT
        )
        if ok:
            return
        if time.monotonic() >= deadline:
            raise AssertionError(
                f"Entering JSON in the editor failed. {problem}: {last_code!r}"
            )


async def check_json_in_editor(editor: Locator, expected_value: JSONValue):
    # copy-and-paste does work on Webkit, but I can't get selecting all editor content
    # and replacing it with the pasted content to work :(
    _raise_for_webkit()

    await _wait_for_editor_rendered(editor)
    ok, problem, last_code = await _wait_for_json_in_editor(
        editor, expected_value, timeout=EDITOR_TIMEOUT
    )
    if not ok:
        raise AssertionError(f"{problem}: {last_code!r}")
