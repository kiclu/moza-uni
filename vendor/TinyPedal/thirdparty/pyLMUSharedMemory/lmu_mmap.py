"""
LMU Memory Map Control for accessing LMU Shared Memory Interface
"""

from __future__ import annotations

import ctypes
import logging

from ._common import get_root_logger_name, platform_mmap

logger = logging.getLogger(get_root_logger_name())


class MMapControl:
    """Memory map control"""

    __slots__ = (
        "_buffer",
        "_mmap_buffer",
        "_live",
        "_mmap_name",
        "_realtime",
        "_struct",
        "data",
        "update",
    )

    def __init__(self, mmap_name: str, data_struct: ctypes.Structure) -> None:
        """Initialize memory map setting

        Args:
            mmap_name: mmap filename.
            data_struct: ctypes data structure, ex. lmu_data.SharedMemoryEvent.
        """
        self._buffer = bytearray()
        self._mmap_buffer = None
        self._mmap_name = mmap_name
        self._struct = data_struct
        self._realtime = None
        self.update = None
        self.data = None

    def __del__(self):
        logger.info("sharedmemory: GC: MMap %s", self._mmap_name)

    def create(self, access_mode: int = 0) -> None:
        """Create mmap instance & initial accessible copy

        Args:
            access_mode: 0 = copy access, 1 = direct access.
        """
        self._mmap_buffer = platform_mmap(
            name=self._mmap_name,
            size=ctypes.sizeof(self._struct),
        )

        # The sim's mapping stays read-only. _live is our copy of it.
        self._live = bytearray(ctypes.sizeof(self._struct))
        self._live[:] = self._mmap_buffer
        self._realtime = self._struct.from_buffer(self._live)
        self._buffer[:] = self._live
        self.data = self._struct.from_buffer(self._buffer)
        self.update = self.__buffer_copy

        mode = "Copy"
        logger.info("sharedmemory: ACTIVE: %s (%s Access)", self._mmap_name, mode)

    def close(self) -> None:
        """Close memory mapping

        Create a final accessible mmap data copy before closing mmap instance.
        """
        self.data = self._struct.from_buffer_copy(self._mmap_buffer)
        self._realtime = None
        try:
            self._mmap_buffer.close()
            logger.info("sharedmemory: CLOSED: %s", self._mmap_name)
        except BufferError:
            logger.error("sharedmemory: buffer error while closing %s", self._mmap_name)
        self.update = None  # unassign update method (for proper garbage collection)

    def __buffer_share(self) -> None:
        """Share buffer access, may result data desync"""

    def __buffer_copy(self) -> None:
        """Copy buffer access, helps avoid data desync"""
        self._live[:] = self._mmap_buffer
        # Check if game updating data. Copy from our snapshot, not the live
        # mapping again: a second pass keeps the game's write busy longer and
        # the wheel lights then treat that as the session ending.
        if (
            self._realtime.generic.events.SME_UPDATE_SCORING
            or self._realtime.generic.events.SME_UPDATE_TELEMETRY
        ) and (
            self._realtime.scoring.scoringInfo.mNumVehicles
            == self._realtime.telemetry.activeVehicles
        ):
            self._buffer[:] = self._live
