"""Scroll action — scroll the LinkedIn feed with human-like behaviour."""
import logging
from typing import Any

from worker.actions.base import BaseAction

logger = logging.getLogger(__name__)


class ScrollAction(BaseAction):
    """Scroll through the LinkedIn feed in a natural, chunked pattern."""

    async def execute(self, num_passes: int = 1) -> int:
        """Perform *num_passes* scroll passes.

        Each pass: chunked scroll → reading pause → possible back-scroll
        → possible random mouse movement.

        Returns the number of passes completed.
        """
        completed = 0

        for pass_num in range(num_passes):
            await self._report_progress(
                "scroll",
                {
                    "pass": pass_num + 1,
                    "total": num_passes,
                    "event_type": "scroll_block_start",
                    "status": "started",
                    "message": f"Starting scroll block {pass_num + 1} of {num_passes}",
                },
            )
            params = self.engine.scroll_params()

            # Chunked scroll
            for chunk_px, delay_ms in zip(
                params["chunks"], params["chunk_delays_ms"]
            ):
                await self.page.mouse.wheel(0, chunk_px)
                await self._human_wait(delay_ms)

            # Reading pause
            await self._human_wait(self.engine.reading_pause_ms())

            # Possible back-scroll
            if self.engine.should_back_scroll():
                await self.page.mouse.wheel(0, -self.engine.back_scroll_px())
                await self._human_wait(self.engine.reading_pause_ms() // 2)

            # Possible random mouse movement
            if self.engine.should_random_mouse_move():
                x, y = self.engine.random_mouse_target()
                await self._move_mouse_naturally(x, y)
                await self._human_wait(self.engine.inter_action_delay_ms())

            completed += 1

            await self._report_progress(
                "scroll",
                {
                    "pass": pass_num + 1,
                    "total": num_passes,
                    "event_type": "scroll_block_finish",
                    "status": "completed",
                    "message": f"Finished scroll block {pass_num + 1} of {num_passes}",
                },
            )

        return completed
