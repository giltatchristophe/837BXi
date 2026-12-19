# Phase 3 — Autonomous Acquisition Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Decouple sonar acquisition from the GUI so recording survives GUI death, validate each IMXU transaction before accumulating, and auto-recover from sonar connection loss.

**Architecture:** Unify the two acquisition loops (`run()` and `run_with_gui()`) into one `_acquisition_loop(stop_event, work_dir)` that uses stdlib `logging` and exposes a status snapshot dict. The GUI becomes a thin viewer/controller that creates the stop Event and reads the snapshot. Per-transaction IMXU validation (magic, packet number) rejects corrupt data before it enters the buffer. TCP reconnection with exponential backoff recovers from sonar link loss. The GUI and acquisition run on the same machine (USV); remote GUI is deferred to a later phase.

**Tech Stack:** Python 3.8+, stdlib only (threading, logging, signal, socket)

**Spec:** `docs/TECHNICAL_AUDIT.md` §6.3, §6.4, §8 items 13–15

## Global Constraints

- Never silently discard sonar packets — log every rejected transaction with ping number and reason
- Never let the GUI control the lifetime of onboard acquisition
- Never allow visualization to block sonar recording
- Preserve raw data and original timestamps
- Python 3.8+ (USV onboard computer), no new dependencies beyond stdlib
- Data Format 11: `nToRead_tcp = 8676`, `max_packet_number = 3`, 4 transactions per ping
- Per-ping: 2048 (header) + 1024 (device list) + 36240 (raw sonar) = 39312 bytes
- Phase 2 deferred I3 (`_ping_mono` at IMXD transmit time) and M3 (`_ping_mono` hasattr → init) are included

## Review Focus

1. **Partial ping after connection drop** — if the sonar disconnects after 2 of 4 transactions, partial data must NOT be written as a ping. Test: `test_partial_ping_abandoned` in Task 0.
2. **Duplicate/out-of-order packet numbers** — if IMXU carries packet 1 when expecting 0, the transaction must be rejected and the current ping abandoned. Test: `test_wrong_packet_number_rejected` in Task 0.
3. **Stop event mid-ping** — if stop is signaled between transaction 2 and 3, the incomplete ping must NOT be written, and the file must be closed cleanly. Test: `test_stop_mid_ping_no_write` in Task 1.
4. **File collision on rapid restart** — if acquisition restarts in the same second, the new file must get a different sequence number. Test: `test_no_file_overwrite` in Task 2.
5. **Reconnection resets all state** — after reconnection, `send_packet_number`, `recv_packet_number`, and `raw_sonar_packets_ctr` must all be 0, and a new file must be opened. Test: `test_reconnect_resets_state` in Task 2.

---

### Task 0: IMXU Validation and State Machine Fixes

**Files:**
- Modify: `DeltaT_Xi_StoreData_pymavlink.py`
- Create: `tests/test_acquisition.py`

**Interfaces:**
- Consumes: nothing new
- Produces:
  - `validate_imxu(self, buf: bytearray, expected_packet: int) -> bool` — True if `buf[0:4] == b'IMXU'` and `struct.unpack_from('<H', buf, 8)[0] == expected_packet`; logs and returns False otherwise
  - `_reset_ping_state(self) -> None` — sets `recv_packet_number = -1`, `send_packet_number = 0`, `raw_sonar_packets_ctr = 0`

- [ ] **Step 1: Write failing tests for IMXU validation**

In `tests/test_acquisition.py`, class `TestImxuValidation`:

```python
def test_valid_imxu_accepted(self):
    buf = bytearray(8676)
    buf[0:4] = b'IMXU'
    struct.pack_into('<H', buf, 8, 2)  # packet 2
    assert store.validate_imxu(buf, 2) is True

def test_invalid_magic_rejected(self):
    buf = bytearray(8676)
    buf[0:4] = b'XXXX'
    struct.pack_into('<H', buf, 8, 0)
    assert store.validate_imxu(buf, 0) is False

def test_wrong_packet_number_rejected(self):
    buf = bytearray(8676)
    buf[0:4] = b'IMXU'
    struct.pack_into('<H', buf, 8, 1)
    assert store.validate_imxu(buf, 0) is False

def test_partial_ping_abandoned(self):
    # recv_packet_number stays at 1 (only 2 of 4 transactions received)
    # ping write check (recv_packet_number >= max_packet_number) must NOT fire
    store = make_store()
    store.recv_packet_number = 1
    assert store.recv_packet_number < store.max_packet_number
```

- [ ] **Step 2: Run tests, verify they fail**

Run: `pytest tests/test_acquisition.py::TestImxuValidation -v`
Expected: FAIL — `validate_imxu` does not exist

- [ ] **Step 3: Implement `validate_imxu(self, buf, expected_packet) -> bool`**

Check magic and packet number. Use `logging.getLogger('cosma.acquisition')` for rejection messages including expected vs actual packet number.

- [ ] **Step 4: Run validation tests, verify pass**

Run: `pytest tests/test_acquisition.py::TestImxuValidation -v`
Expected: 4 PASS

- [ ] **Step 5: Write failing tests for state machine bugs**

Class `TestStateMachine`:

```python
def test_recv_packet_reset_after_ping(self):
    store = make_store()
    store.recv_packet_number = 3
    store._reset_ping_state()
    assert store.recv_packet_number == -1
    assert store.send_packet_number == 0
    assert store.raw_sonar_packets_ctr == 0

def test_stale_recv_no_double_write(self):
    # After _reset_ping_state(), the write check must NOT fire
    store = make_store()
    store._reset_ping_state()
    assert store.recv_packet_number < store.max_packet_number  # -1 < 3
```

- [ ] **Step 6: Run, verify they fail**

Run: `pytest tests/test_acquisition.py::TestStateMachine -v`
Expected: FAIL — `_reset_ping_state` does not exist

- [ ] **Step 7: Implement `_reset_ping_state(self)` and wire it into both loops**

Add method. Call it after `write_ping_to_file()` in both `run()` and `run_with_gui()`, replacing the existing `self.send_packet_number = 0` lines. Initialize `recv = False` before each `while` loop. Replace bare `if self.ser_buf_tcp[0:4] == b'IMXU'` checks with `self.validate_imxu(self.ser_buf_tcp, self.send_packet_number)`.

- [ ] **Step 8: Run all tests, verify pass. Run full suite.**

Run: `pytest tests/ -v`
Expected: all pass (existing 35 + new ~6)

- [ ] **Step 9: Commit**

```bash
git add DeltaT_Xi_StoreData_pymavlink.py tests/test_acquisition.py
git commit -m "feat: IMXU transaction validation and state machine fixes"
```

---

### Task 1: Unified Acquisition Loop with Logging

**Files:**
- Modify: `DeltaT_Xi_StoreData_pymavlink.py`
- Create: `tests/fake_sonar.py`
- Modify: `tests/test_acquisition.py`

**Interfaces:**
- Consumes: `validate_imxu`, `_reset_ping_state` from Task 0
- Produces:
  - `_acquisition_loop(self, stop_event: threading.Event, work_dir: str) -> None` — the single loop, used by `run()`, `run_with_gui()`, and tests
  - `self._status: dict` — snapshot with keys: `ping_number`, `file_size`, `filename`, `connected`, `recording`, `gps_lat`, `gps_lon`, `gps_age`, `attitude_age`
  - `FakeSonar` class in `tests/fake_sonar.py`

- [ ] **Step 1: Create `tests/fake_sonar.py`**

```python
class FakeSonar:
    """TCP server replaying canned IMXU responses."""
    def __init__(self): ...        # Binds 127.0.0.1:0, stores self.port
    def start(self, pings=1): ...  # Background thread serves N pings then stops
    def wait_done(self, timeout=5): ...  # Blocks until serving complete
    def close(self): ...
```

Protocol per transaction: recv IMXD (1152 bytes for packet 0, 128 for packets 1–3), send 8676-byte IMXU with `b'IMXU'` magic and correct packet number at bytes 8–9 (uint16 LE).

- [ ] **Step 2: Write failing test `test_one_ping_written`**

In `tests/test_acquisition.py`, class `TestAcquisitionLoop`:

```python
def test_one_ping_written(self, tmp_path):
    with FakeSonar() as sonar:
        sonar.start(pings=1)
        store = DeltaTXiStoreData(ip_addr='127.0.0.1', port=sonar.port,
                                   range_m=100, gain_db=10, enable_mavlink=False)
        stop = threading.Event()
        t = threading.Thread(target=store._acquisition_loop, args=(stop, str(tmp_path)))
        t.start()
        sonar.wait_done(timeout=10)
        time.sleep(0.5)
        stop.set()
        t.join(timeout=5)
    files = list(tmp_path.glob('*.IGX'))
    assert len(files) == 1
    assert files[0].stat().st_size == 39312
```

- [ ] **Step 3: Write failing test `test_stop_mid_ping_no_write`** (Review Focus #3)

```python
def test_stop_mid_ping_no_write(self, tmp_path):
    # FakeSonar sends only 2 of 4 transactions then pauses indefinitely
    # Set stop_event while sonar is paused
    # Verify: 0 pings written, file closed cleanly
```

FakeSonar with `pings=0, partial_transactions=2` — sends 2 transactions then blocks.

- [ ] **Step 4: Run tests, verify they fail**

Run: `pytest tests/test_acquisition.py::TestAcquisitionLoop -v`
Expected: FAIL — `_acquisition_loop` does not exist

- [ ] **Step 5: Implement FakeSonar**

The server thread accepts one connection, loops over pings (each = 4 IMXD recv + IMXU send), then closes the connection.

- [ ] **Step 6: Implement `_acquisition_loop(self, stop_event, work_dir)`**

Merge the bodies of `run()` and `run_with_gui()` into one method. Key changes:
- Loop: `while not stop_event.is_set()`
- Use `logging.getLogger('cosma.acquisition')` — no `print()`, no `gui_instance`
- Call `validate_imxu()` for IMXU checks
- Call `_reset_ping_state()` after ping write
- On validation failure: log, `_reset_ping_state()`, continue
- Update `self._status` after each ping
- `self._ping_mono = time.monotonic()` right after `send_tcp_sonar_switches_imxd()` succeeds when `send_packet_number == 0` (Phase 2 deferred I3)
- Initialize `self._ping_mono = 0.0` and `self._status = {}` in `__init__` (Phase 2 deferred M3)
- Pass `work_dir` to `open_record_file(work_dir)` — update `make_auto_igx_file` to use `Path(work_dir)` for glob and file creation
- Socket creation and connect happen inside this method

- [ ] **Step 7: Rewire `run()` to delegate**

```python
def run(self):
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    try:
        self._acquisition_loop(stop, os.getcwd())
    except KeyboardInterrupt:
        stop.set()
```

- [ ] **Step 8: Rewire `run_with_gui()` as transitional bridge**

Create an internal `threading.Event`. Monitor `gui_instance.is_running` in a daemon thread and set the event when it becomes False. Delegate to `_acquisition_loop`. (Task 3 replaces this with direct Event passing.)

- [ ] **Step 9: Run tests, verify pass. Run full suite.**

Run: `pytest tests/ -v`
Expected: all pass

- [ ] **Step 10: Commit**

```bash
git add DeltaT_Xi_StoreData_pymavlink.py tests/fake_sonar.py tests/test_acquisition.py
git commit -m "feat: unified acquisition loop with logging and status snapshot"
```

---

### Task 2: Reconnection and File Safety

**Files:**
- Modify: `DeltaT_Xi_StoreData_pymavlink.py`
- Modify: `tests/test_acquisition.py`
- Modify: `tests/fake_sonar.py`

**Interfaces:**
- Consumes: `_acquisition_loop`, `_reset_ping_state`, `FakeSonar` from Tasks 0–1
- Produces: `_connect_sonar(self, ip: str, port: int) -> socket.socket` — extracted connection logic, returns connected socket or raises

- [ ] **Step 1: Extend FakeSonar for drop-and-restart**

Add `FakeSonar(drop_after_transactions=N)` — close connection after N transactions. Add `restart(pings=1)` — listen again for a new connection.

- [ ] **Step 2: Write failing tests**

Class `TestReconnection`:

```python
def test_reconnect_after_drop(self, tmp_path):
    # FakeSonar drops after 2 transactions, restarts, serves 1 complete ping
    # Verify: acquisition reconnects, at least 1 valid IGX file exists

def test_reconnect_resets_state(self, tmp_path):
    # After reconnection, verify send_packet_number == 0,
    # recv_packet_number == -1, raw_sonar_packets_ctr == 0

def test_no_file_overwrite(self, tmp_path):
    # Pre-create a file matching the expected name pattern
    # Call open_record_file(work_dir) → must pick different sequence number
    existing = tmp_path / "20261219-120000-0001.IGX"
    existing.write_bytes(b'\x00')
    store.base_timestamp = "20261219-120000"
    store.open_record_file(str(tmp_path))
    assert store.record_filename != str(existing)
```

- [ ] **Step 3: Run tests, verify they fail**

Run: `pytest tests/test_acquisition.py::TestReconnection -v`
Expected: FAIL

- [ ] **Step 4: Extract `_connect_sonar(self) -> None`**

Move socket creation + `sock.connect()` from `_acquisition_loop` into `_connect_sonar()`. Store result in `self.sock`.

- [ ] **Step 5: Add reconnection with backoff**

In `_acquisition_loop`, wrap the inner send/recv sequence in a try/except for `socket.error` and `OSError`. On error: log, close socket, `_reset_ping_state()`, close current record file, sleep with backoff (1, 2, 4, 8, 16, 30s max), call `_connect_sonar()`, open new record file. Reset backoff on successful ping write.

- [ ] **Step 6: Ensure `open_record_file(work_dir)` never overwrites**

`make_auto_igx_file` already globs for existing files and increments the sequence number. Verify this works with `work_dir` parameter. The glob target is `Path(work_dir).glob(f"{base_timestamp}-*.IGX")`.

- [ ] **Step 7: Run tests, verify pass. Run full suite.**

Run: `pytest tests/ -v`
Expected: all pass

- [ ] **Step 8: Commit**

```bash
git add DeltaT_Xi_StoreData_pymavlink.py tests/fake_sonar.py tests/test_acquisition.py
git commit -m "feat: sonar reconnection with backoff and file safety"
```

---

### Task 3: GUI Adaptation

**Files:**
- Modify: `DeltaT_Xi_GUI_pymavlink.py`
- Modify: `DeltaT_Xi_StoreData_pymavlink.py` (remove transitional bridge from Task 1)

**Interfaces:**
- Consumes: `_acquisition_loop(stop_event, work_dir)`, `self._status` from Tasks 1–2

- [ ] **Step 1: Add `TkLogHandler` class in `DeltaT_Xi_GUI_pymavlink.py`**

```python
class TkLogHandler(logging.Handler):
    def __init__(self, text_widget: scrolledtext.ScrolledText, root: tk.Tk): ...
    def emit(self, record: logging.LogRecord) -> None: ...
        # format, then root.after(0, self._append, msg)
```

- [ ] **Step 2: Rewrite `start_acquisition()`**

Create `self.stop_event = threading.Event()`. Thread target calls `self.sonar._acquisition_loop(self.stop_event, self.export_path_var.get())`. Thread is NOT `daemon=True`. Attach `TkLogHandler` to `logging.getLogger('cosma.acquisition')`.

- [ ] **Step 3: Rewrite `stop_acquisition()`**

`self.stop_event.set()`. Join thread with `timeout=10`. Do NOT call `close_record_file()` from GUI — the acquisition loop owns the file lifecycle. Remove handler on stop.

- [ ] **Step 4: Rewrite `update_status()` to use Tk timer**

Replace `while True` + `time.sleep(1)` thread with `self.root.after(1000, self._poll_status)`. Read `self.sonar._status` for display values. No separate thread needed.

- [ ] **Step 5: Remove `acquisition_thread()` method's `os.chdir` call**

The `work_dir` is now a parameter to `_acquisition_loop`.

- [ ] **Step 6: Remove `run_with_gui()` transitional bridge**

The GUI now calls `_acquisition_loop` directly. Delete `run_with_gui()` or leave as a thin deprecated wrapper.

- [ ] **Step 7: Run full test suite**

Run: `pytest tests/ -v`
Expected: all pass

- [ ] **Step 8: Commit**

```bash
git add DeltaT_Xi_GUI_pymavlink.py DeltaT_Xi_StoreData_pymavlink.py
git commit -m "feat: GUI decoupled from acquisition lifecycle"
```

---

## Closing

- [ ] **Step 1: Version bump to v1.05**

Update `VERSIONINFO` in `DeltaT_Xi_StoreData_pymavlink.py` to `"Xi_StoreData v1.05 Python (pymavlink GPS/IMU Integration)"`.

- [ ] **Step 2: Verify golden bytes test**

Run: `pytest tests/test_golden_bytes.py -v`
Expected: PASS (header layout unchanged). If it fails because logging changed print output, regenerate `tests/golden_header.bin`.

- [ ] **Step 3: Run full test suite**

Run: `pytest tests/ -v`
Expected: all pass

- [ ] **Step 4: Commit**

```bash
git add -A
git commit -m "chore: version bump v1.05, Phase 3 complete"
```

---

## Deferred

- PySide6 GUI rewrite (Phase 4)
- Remote GUI on separate machine (IPC/network protocol)
- Sonar data decoding and visualization
- 83P conversion (Phase 5)
