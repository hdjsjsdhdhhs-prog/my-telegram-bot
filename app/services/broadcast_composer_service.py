"""Framework-independent broadcast composer and button-builder policies."""

from app.enums import BroadcastContentType
from app.schemas.broadcast import (
    BROADCAST_BUTTON_LIMIT,
    BROADCAST_BUTTONS_PER_ROW_LIMIT,
    BroadcastButton,
    BroadcastDraft,
    BroadcastRequest,
)


class BroadcastComposerService:
    """Build and validate small broadcast drafts kept in FSM storage."""

    def start(self, content_type: BroadcastContentType) -> BroadcastDraft:
        """Start an empty draft for a validated content type."""
        return BroadcastDraft(content_type=content_type)

    def button(self, draft: BroadcastDraft, index: int) -> BroadcastButton:
        """Return one button by its stable flattened composer index."""
        rows = [list(row) for row in draft.buttons]
        row_index, column_index = self._position(rows, index)
        return rows[row_index][column_index]

    def set_content(
        self,
        draft: BroadcastDraft,
        *,
        text: str | None,
        file_id: str | None = None,
    ) -> BroadcastDraft:
        """Set text or Telegram file ID while validating the complete payload shape."""
        candidate = draft.model_copy(update={"text": text, "file_id": file_id})
        BroadcastRequest(**candidate.model_dump())
        return candidate

    def update_text(self, draft: BroadcastDraft, text: str | None) -> BroadcastDraft:
        """Update text/caption and revalidate Telegram length limits."""
        candidate = draft.model_copy(update={"text": text})
        BroadcastRequest(**candidate.model_dump())
        return candidate

    def add_button(
        self,
        draft: BroadcastDraft,
        *,
        text: str,
        url: str,
        same_row: bool,
    ) -> BroadcastDraft:
        """Append one validated URL button to the last or a new row."""
        button = BroadcastButton(text=text, url=url)
        rows = [list(row) for row in draft.buttons]
        if sum(len(row) for row in rows) >= BROADCAST_BUTTON_LIMIT:
            raise ValueError("Broadcast button limit reached")
        if same_row and rows and len(rows[-1]) < BROADCAST_BUTTONS_PER_ROW_LIMIT:
            rows[-1].append(button)
        else:
            rows.append([button])
        return draft.model_copy(update={"buttons": tuple(tuple(row) for row in rows)})

    def edit_button(
        self,
        draft: BroadcastDraft,
        index: int,
        *,
        text: str,
        url: str,
    ) -> BroadcastDraft:
        """Replace one button while preserving its row position."""
        button = BroadcastButton(text=text, url=url)
        rows = [list(row) for row in draft.buttons]
        row_index, column_index = self._position(rows, index)
        rows[row_index][column_index] = button
        return draft.model_copy(update={"buttons": tuple(tuple(row) for row in rows)})

    def remove_button(self, draft: BroadcastDraft, index: int) -> BroadcastDraft:
        """Remove one button and collapse an empty row."""
        rows = [list(row) for row in draft.buttons]
        row_index, column_index = self._position(rows, index)
        rows[row_index].pop(column_index)
        if not rows[row_index]:
            rows.pop(row_index)
        return draft.model_copy(update={"buttons": tuple(tuple(row) for row in rows)})

    def move_button(self, draft: BroadcastDraft, index: int, direction: int) -> BroadcastDraft:
        """Swap a button with its neighbor while preserving configured row sizes."""
        if direction not in {-1, 1}:
            raise ValueError("Button direction must be -1 or 1")
        rows = [list(row) for row in draft.buttons]
        flat = [button for row in rows for button in row]
        target = index + direction
        if index < 0 or index >= len(flat) or target < 0 or target >= len(flat):
            return draft
        flat[index], flat[target] = flat[target], flat[index]
        rebuilt: list[tuple[BroadcastButton, ...]] = []
        offset = 0
        for row in rows:
            rebuilt.append(tuple(flat[offset : offset + len(row)]))
            offset += len(row)
        return draft.model_copy(update={"buttons": tuple(rebuilt)})

    def build(self, draft: BroadcastDraft) -> BroadcastRequest:
        """Create the immutable request persisted only after explicit confirmation."""
        return BroadcastRequest(**draft.model_dump())

    @staticmethod
    def _position(
        rows: list[list[BroadcastButton]], index: int
    ) -> tuple[int, int]:
        if index < 0:
            raise ValueError("Unknown broadcast button")
        offset = 0
        for row_index, row in enumerate(rows):
            if index < offset + len(row):
                return row_index, index - offset
            offset += len(row)
        raise ValueError("Unknown broadcast button")
