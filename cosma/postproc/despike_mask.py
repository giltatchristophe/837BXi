"""Despike mask — boolean ping x beam array with undo/redo and persistence."""
import pathlib
from typing import Optional

import numpy as np


_MAX_UNDO = 50


class DespikeMask:
    def __init__(self, num_pings: int, num_beams: int):
        self._mask = np.zeros((num_pings, num_beams), dtype=bool)
        self._undo_stack: list[np.ndarray] = []
        self._redo_stack: list[np.ndarray] = []

    @property
    def mask(self) -> np.ndarray:
        return self._mask

    @property
    def num_pings(self) -> int:
        return self._mask.shape[0]

    @property
    def num_beams(self) -> int:
        return self._mask.shape[1]

    def is_rejected(self, ping: int, beam: int) -> bool:
        return bool(self._mask[ping, beam])

    def reject(self, pings: np.ndarray, beams: np.ndarray):
        self._push_undo()
        self._mask[pings, beams] = True

    def unreject(self, pings: np.ndarray, beams: np.ndarray):
        self._push_undo()
        self._mask[pings, beams] = False

    def _push_undo(self):
        self._undo_stack.append(self._mask.copy())
        self._redo_stack.clear()
        if len(self._undo_stack) > _MAX_UNDO:
            self._undo_stack.pop(0)

    def undo(self):
        if not self._undo_stack:
            return
        self._redo_stack.append(self._mask.copy())
        self._mask = self._undo_stack.pop()

    def redo(self):
        if not self._redo_stack:
            return
        self._undo_stack.append(self._mask.copy())
        self._mask = self._redo_stack.pop()

    def save(self, path: pathlib.Path):
        np.savez_compressed(
            str(path), mask=self._mask,
            num_pings=self.num_pings, num_beams=self.num_beams)

    @classmethod
    def load(cls, path: pathlib.Path,
             expected_pings: Optional[int] = None,
             expected_beams: Optional[int] = None) -> "DespikeMask":
        data = np.load(str(path))
        mask_arr = data["mask"]
        if expected_pings is not None or expected_beams is not None:
            ep = expected_pings if expected_pings is not None else mask_arr.shape[0]
            eb = expected_beams if expected_beams is not None else mask_arr.shape[1]
            if mask_arr.shape != (ep, eb):
                raise ValueError(
                    f"Mask shape {mask_arr.shape} does not match "
                    f"expected shape ({ep}, {eb})")
        obj = cls.__new__(cls)
        obj._mask = mask_arr.astype(bool)
        obj._undo_stack = []
        obj._redo_stack = []
        return obj
