"""
ACC Memory Map Control for accessing ACC Shared Memory Interface
"""

from __future__ import annotations

import ctypes
import logging

from ._common import get_root_logger_name, platform_mmap, set_mmap_name
from .acc_data import ACCConstants

logger = logging.getLogger(get_root_logger_name())


class MMapControl:
    """Memory map control"""

    __slots__ = (
        "_base_name",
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
            data_struct: ctypes data structure, ex. acc_data.SharedMemoryEvent.
        """
        self._base_name = mmap_name
        self._buffer = bytearray()
        self._mmap_buffer = None
        self._mmap_name = mmap_name
        self._struct = data_struct
        self._realtime = None
        self.update = None
        self.data = None

    def __del__(self):
        logger.info("sharedmemory: GC: MMap %s", self._mmap_name)

    def create(self, access_mode: int = 0, mmap_prefix: str = "") -> None:
        """Create mmap instance & initial accessible copy

        Args:
            access_mode: 0 = copy access, 1 = direct access.
            mmap_prefix: mmap name prefix to be appended to base name; always point to 'Local\\' on windows.
        """
        # Set mmap name
        self._mmap_name = set_mmap_name(
            basename=self._base_name,
            prefix=mmap_prefix,
        )

        # Create mmap instance
        self._mmap_buffer = platform_mmap(
            name=self._mmap_name,
            size=ctypes.sizeof(self._struct),
        )

        # Create buffer
        self._live = bytearray(ctypes.sizeof(self._struct))
        self._live[:] = self._mmap_buffer
        self._realtime = self._struct.from_buffer(self._live)
        self._buffer[:] = self._live
        self.data = self._struct.from_buffer(self._buffer)
        if access_mode:
            self.update = self.__buffer_copy_all
        else:
            if self._base_name == ACCConstants.MM_PHYSICS_FILE_NAME:
                self.update = self.__buffer_physics
            elif self._base_name == ACCConstants.MM_GRAPHICS_FILE_NAME:
                self.update = self.__buffer_graphics
            elif self._base_name == ACCConstants.MM_STATIC_FILE_NAME:
                self.update = self.__buffer_static
            else:
                self.update = self.__buffer_share

        mode = "Direct" if access_mode else "Copy"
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

    def __buffer_copy_all(self) -> None:
        """Refresh the private copy. The sim mapping is never written."""
        self._live[:] = self._mmap_buffer
        self._buffer[:] = self._live

    def _pull(self) -> None:
        self._live[:] = self._mmap_buffer

    def __buffer_physics(self) -> None:
        """Copy buffer access - physics, helps avoid data desync"""
        # Game resets physics data to 0 when paused
        self._pull()
        if self._realtime.currentMaxRPM == 0:  # check max RPM before update
            self.data.packetId = self._realtime.packetId  # keep packetId synced
            self.data.currentMaxRPM = 0
        elif self.data.packetId != self._realtime.packetId:
            self._buffer[:] = self._mmap_buffer

    def __buffer_graphics(self) -> None:
        """Copy buffer access - graphics, helps avoid data desync"""
        self._pull()
        realtime = self._realtime
        if (
            self.data.packetId != realtime.packetId
            and realtime.activeCars <= ACCConstants.MAX_MAPPED_VEHICLES
        ):
            self._buffer[:] = self._mmap_buffer

    def __buffer_static(self) -> None:
        """Copy buffer access - static, helps avoid data desync"""
        self._pull()
        realtime = self._realtime
        if (
            realtime.smVersion
            and realtime.carModel
            and realtime.trackName
            and realtime.wetTyresName
        ):
            self._buffer[:] = self._mmap_buffer
