"""Framework-independent broadcast composer validation tests."""

import pytest

from app.enums import BroadcastContentType
from app.schemas.broadcast import TELEGRAM_CAPTION_LIMIT, TELEGRAM_TEXT_LIMIT
from app.services.broadcast_composer_service import BroadcastComposerService


@pytest.mark.parametrize(
    "content_type",
    [
        BroadcastContentType.PHOTO,
        BroadcastContentType.VIDEO,
        BroadcastContentType.ANIMATION,
        BroadcastContentType.DOCUMENT,
    ],
)
def test_media_compositions_retain_telegram_file_ids(
    content_type: BroadcastContentType,
) -> None:
    """Every supported media type builds from a Telegram file ID without downloads."""
    composer = BroadcastComposerService()

    draft = composer.set_content(
        composer.start(content_type),
        text="<b>Caption</b>",
        file_id="telegram-file-id",
    )
    request = composer.build(draft)

    assert request.content_type is content_type
    assert request.file_id == "telegram-file-id"
    assert request.text == "<b>Caption</b>"


def test_text_composition_requires_valid_content() -> None:
    """Empty and oversized text is rejected before a durable job is created."""
    composer = BroadcastComposerService()
    draft = composer.start(BroadcastContentType.TEXT)

    with pytest.raises(ValueError, match="non-empty"):
        composer.set_content(draft, text="")
    with pytest.raises(ValueError, match="character limit"):
        composer.set_content(draft, text="x" * (TELEGRAM_TEXT_LIMIT + 1))


def test_media_caption_limit_is_validated() -> None:
    """Telegram caption limits fail in the composer instead of during mass delivery."""
    composer = BroadcastComposerService()
    draft = composer.start(BroadcastContentType.PHOTO)

    with pytest.raises(ValueError, match="Caption exceeds"):
        composer.set_content(
            draft,
            text="x" * (TELEGRAM_CAPTION_LIMIT + 1),
            file_id="photo-id",
        )


def test_button_builder_supports_rows_edit_remove_and_reorder() -> None:
    """Button mutations preserve a bounded immutable layout."""
    composer = BroadcastComposerService()
    draft = composer.set_content(
        composer.start(BroadcastContentType.TEXT),
        text="Message",
    )
    draft = composer.add_button(
        draft,
        text="Store",
        url="https://store.test",
        same_row=False,
    )
    draft = composer.add_button(
        draft,
        text="Support",
        url="https://support.test",
        same_row=True,
    )
    draft = composer.add_button(
        draft,
        text="Info",
        url="https://info.test",
        same_row=False,
    )

    assert [[button.text for button in row] for row in draft.buttons] == [
        ["Store", "Support"],
        ["Info"],
    ]

    draft = composer.move_button(draft, 2, -1)
    draft = composer.edit_button(
        draft,
        0,
        text="Open Store",
        url="https://store.test/app",
    )
    draft = composer.remove_button(draft, 2)
    request = composer.build(draft)

    assert [[button.text for button in row] for row in request.buttons] == [
        ["Open Store", "Info"],
    ]


@pytest.mark.parametrize(
    "url",
    ["", "javascript:alert(1)", "http://insecure.test", "not-a-url"],
)
def test_button_builder_rejects_unsafe_urls(url: str) -> None:
    """Broadcast URL buttons are restricted to validated HTTPS destinations."""
    composer = BroadcastComposerService()
    draft = composer.set_content(
        composer.start(BroadcastContentType.TEXT),
        text="Message",
    )

    with pytest.raises(ValueError):
        composer.add_button(draft, text="Unsafe", url=url, same_row=False)


def test_button_builder_rejects_unknown_positions() -> None:
    """Manipulated callback indexes cannot address a nonexistent button."""
    composer = BroadcastComposerService()
    draft = composer.set_content(
        composer.start(BroadcastContentType.TEXT),
        text="Message",
    )

    with pytest.raises(ValueError, match="Unknown broadcast button"):
        composer.remove_button(draft, 999)
