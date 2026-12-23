"""Tests for the shared memory reader.

The real byte layout can only be confirmed against a running game, so these
tests build buffers with the same struct definitions and prove the reader
picks the right layout, decodes it, and - importantly - refuses to trust
buffers that do not make sense.
"""
import ctypes
import os
import tempfile
import unittest

from lmufuel.sources.sharedmem import LAYOUTS, LmuSharedMemorySource

PACK = 8
L = LAYOUTS[PACK]


def build_buffers(track_length=13626.0, fuel=64.5, capacity=110.0,
                  elapsed=20000.0, end=21600.0, corrupt_fuel=False, pack=PACK):
    L = LAYOUTS[pack]
    scoring = L["rF2Scoring"]()
    scoring.mVersionUpdateBegin = scoring.mVersionUpdateEnd = 7
    info = scoring.mScoringInfo
    info.mTrackName = b"Circuit de la Sarthe"
    info.mCurrentET = elapsed
    info.mEndET = end
    info.mLapDist = track_length
    info.mNumVehicles = 3
    info.mGamePhase = 5
    info.mSession = 10

    specs = [
        (101, b"Hypercar Leader", b"Hypercar", 1, 120, 9000.0, 208.0, False),
        (102, b"Rival GT3", b"LMGT3", 4, 110, 4000.0, 232.0, False),
        (103, b"Test Driver", b"LMGT3", 5, 109, 6813.0, 233.0, True),
    ]
    for i, (vid, name, klass, place, laps, dist, last, is_me) in enumerate(specs):
        v = scoring.mVehicles[i]
        v.mID = vid
        v.mDriverName = name
        v.mVehicleName = name
        v.mVehicleClass = klass
        v.mPlace = place
        v.mTotalLaps = laps
        v.mLapDist = dist
        v.mLastLapTime = last
        v.mBestLapTime = last - 1.0
        v.mIsPlayer = is_me
        v.mInPits = False
        v.mPitState = 0

    telemetry = L["rF2Telemetry"]()
    telemetry.mVersionUpdateBegin = telemetry.mVersionUpdateEnd = 7
    telemetry.mNumVehicles = 3
    for i, (vid, *_rest) in enumerate(specs):
        vt = telemetry.mVehicles[i]
        vt.mID = vid
        vt.mFuel = 80.0
        vt.mFuelCapacity = capacity
    telemetry.mVehicles[2].mFuel = 9999.0 if corrupt_fuel else fuel
    return bytes(scoring), bytes(telemetry)


class TestSharedMemoryReader(unittest.TestCase):
    def source(self, **kw):
        d = tempfile.mkdtemp()
        scoring, telemetry = build_buffers(**kw)
        with open(os.path.join(d, "scoring.bin"), "wb") as fh:
            fh.write(scoring)
        with open(os.path.join(d, "telemetry.bin"), "wb") as fh:
            fh.write(telemetry)
        src = LmuSharedMemorySource(dump_dir=d)
        src.open()
        return src

    def test_picks_the_layout_matching_the_buffer_size(self):
        src = self.source()
        self.assertEqual(src.pack, PACK)
        self.assertTrue(src.telemetry_ok)

    def test_decodes_session_and_track(self):
        snap = self.source().read()
        self.assertEqual(snap.track_name, "Circuit de la Sarthe")
        self.assertAlmostEqual(snap.track_length, 13626.0)
        self.assertAlmostEqual(snap.session_time_remaining, 1900.0)   # the latest green

    def test_decodes_the_field_and_finds_the_player(self):
        snap = self.source().read()
        self.assertEqual(len(snap.cars), 3)
        self.assertEqual(snap.player.driver, "Test Driver")
        self.assertEqual(snap.player.car_class, "LMGT3")
        self.assertEqual(snap.leader.driver, "Hypercar Leader")
        self.assertEqual(snap.leader.car_class, "Hypercar")

    def test_fuel_is_matched_to_the_player_by_slot_id(self):
        # The player is third in the buffer: a naive read would report 80 L.
        snap = self.source().read()
        self.assertAlmostEqual(snap.fuel, 64.5)
        self.assertAlmostEqual(snap.fuel_capacity, 110.0)

    def test_lap_fraction_from_distance(self):
        snap = self.source().read()
        self.assertAlmostEqual(snap.player.lap_fraction(snap.track_length), 0.5, places=3)

    def test_validation_passes_on_sane_buffers(self):
        ok, problems = self.source().validate()
        self.assertTrue(ok, problems)

    def test_validation_rejects_impossible_fuel(self):
        ok, problems = self.source(corrupt_fuel=True).validate()
        self.assertFalse(ok)
        self.assertTrue(any("fuel" in p for p in problems))

    def test_validation_rejects_impossible_track_length(self):
        ok, problems = self.source(track_length=3.0).validate()
        self.assertFalse(ok)
        self.assertTrue(any("track length" in p for p in problems))

    def test_mismatched_buffer_size_is_reported_clearly(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "scoring.bin"), "wb") as fh:
            fh.write(b"\x00" * 1234)
        src = LmuSharedMemorySource(dump_dir=d)
        with self.assertRaises(Exception) as ctx:
            src.open()
        self.assertIn("1234 bytes", str(ctx.exception))

    def test_both_candidate_layouts_have_distinct_sizes(self):
        sizes = {p: ctypes.sizeof(l["rF2Scoring"]) for p, l in LAYOUTS.items()}
        self.assertEqual(len(set(sizes.values())), len(sizes))


class FakeSection:
    """Stands in for a Windows shared section, page rounding included."""

    PAGE = 4096

    def __init__(self, data: bytes):
        self.data = data
        # Windows rounds a section up to a whole number of pages, which is
        # precisely why a view larger than the struct can still succeed.
        pages = -(-len(data) // self.PAGE)
        self.mapped_limit = pages * self.PAGE

    def view(self, size: int):
        if size > self.mapped_limit:
            raise OSError("cannot map beyond the section")
        return FakeView(self.data, size)


class FakeView:
    def __init__(self, data, size):
        self.data = data + b"\x00" * max(0, size - len(data))
        self.size = size
        self.pos = 0

    def seek(self, pos):
        self.pos = pos

    def read(self, n):
        chunk = self.data[self.pos:self.pos + n]
        self.pos += n
        return chunk

    def __len__(self):
        return self.size

    def close(self):
        pass


class TestLayoutSelectionOnWindows(unittest.TestCase):
    """The layout must be identified by content, not by what size will map.

    The real trap: Windows rounds a section up to a 4 KB page, so both
    candidate layouts map successfully out of the same object and size proves
    nothing. Picking by size chose wrongly and read every field four bytes
    late - a track name missing its first characters, lap distances of -1.
    """

    def setUp(self):
        import lmufuel.sources.sharedmem as sm
        self.sm = sm
        self._saved_map = sm.LmuSharedMemorySource._map
        self._saved_platform = sm.sys.platform

    def tearDown(self):
        self.sm.LmuSharedMemorySource._map = self._saved_map
        self.sm.sys.platform = self._saved_platform

    def install(self, published_pack):
        """Publish buffers in `published_pack` and pretend to be Windows."""
        scoring, telemetry = build_buffers(pack=published_pack)
        sections = {
            self.sm.SCORING_MMAP: FakeSection(scoring),
            self.sm.TELEMETRY_MMAP: FakeSection(telemetry),
        }
        self.attempts = []

        def _map(inner_self, tag, size):
            self.attempts.append((tag, size))
            try:
                return sections[tag].view(size)
            except OSError as exc:
                raise self.sm.SourceError(str(exc)) from exc

        self.sm.LmuSharedMemorySource._map = _map
        self.sm.sys.platform = "win32"

    def test_identifies_a_pack4_game_even_though_pack8_also_maps(self):
        # This is the exact failure seen on a real machine.
        self.install(published_pack=4)
        src = LmuSharedMemorySource()
        src.open()
        self.assertEqual(src.pack, 4)
        snap = src.read()
        self.assertEqual(snap.track_name, "Circuit de la Sarthe")
        self.assertAlmostEqual(snap.track_length, 13626.0)

    def test_identifies_a_pack8_game(self):
        self.install(published_pack=8)
        src = LmuSharedMemorySource()
        src.open()
        self.assertEqual(src.pack, 8)
        self.assertEqual(src.read().track_name, "Circuit de la Sarthe")

    def test_both_sizes_really_do_map_so_size_cannot_decide(self):
        section = FakeSection(build_buffers(pack=4)[0])
        for pack in LAYOUTS:
            size = ctypes.sizeof(LAYOUTS[pack]["rF2Scoring"])
            section.view(size)      # must not raise for either candidate

    def test_the_telemetry_buffer_is_found_and_gives_fuel(self):
        self.install(published_pack=4)
        src = LmuSharedMemorySource()
        src.open()
        self.assertTrue(src.telemetry_ok)
        self.assertAlmostEqual(src.read().fuel, 64.5)

    def test_an_oversized_telemetry_request_falls_back_to_a_smaller_one(self):
        # pack=8 telemetry is bigger than a pack=4 section rounds up to.
        self.install(published_pack=4)
        src = LmuSharedMemorySource()
        src.open()
        sizes = [s for tag, s in self.attempts if tag == self.sm.TELEMETRY_MMAP]
        self.assertTrue(src.telemetry_ok)
        self.assertLessEqual(min(sizes), ctypes.sizeof(LAYOUTS[4]["rF2Telemetry"]))

    def test_a_size_is_always_requested_never_zero(self):
        self.install(published_pack=4)
        LmuSharedMemorySource().open()
        self.assertTrue(all(size > 0 for _tag, size in self.attempts))

    def test_garbage_is_refused_rather_than_misread(self):
        sections = {
            self.sm.SCORING_MMAP: FakeSection(b"\x7f" * 80000),
            self.sm.TELEMETRY_MMAP: FakeSection(b"\x00" * 250000),
        }

        def _map(inner_self, tag, size):
            return sections[tag].view(size)
        self.sm.LmuSharedMemorySource._map = _map
        self.sm.sys.platform = "win32"
        with self.assertRaises(Exception) as ctx:
            LmuSharedMemorySource().open()
        self.assertIn("does not match any known layout", str(ctx.exception))


class TestLayoutScoring(unittest.TestCase):
    def test_the_right_layout_scores_higher_than_the_wrong_one(self):
        data, _ = build_buffers(pack=4)
        right, _ = LmuSharedMemorySource.score_layout(data, LAYOUTS[4])
        wrong, why = LmuSharedMemorySource.score_layout(data, LAYOUTS[8])
        self.assertGreater(right, wrong)
        self.assertTrue(why)

    def test_a_four_byte_shift_is_caught(self):
        # Reading four bytes late is what produced "uit de Spa-Francorchamps".
        # Pad to the page boundary as a real mapped view would be, so the
        # wrong layout actually parses rather than being refused for length.
        data, _ = build_buffers(pack=4)
        padded = data + b"\x00" * (77824 - len(data))
        _score, why = LmuSharedMemorySource.score_layout(padded, LAYOUTS[8])
        self.assertTrue(any("track" in w for w in why), why)

    def test_the_shifted_read_really_does_lose_the_first_characters(self):
        # Demonstrates the symptom seen in the field, so it stays caught.
        import ctypes
        data, _ = build_buffers(pack=4)
        padded = data + b"\x00" * (77824 - len(data))
        wrong = LAYOUTS[8]["rF2Scoring"].from_buffer_copy(
            padded[:ctypes.sizeof(LAYOUTS[8]["rF2Scoring"])])
        misread = wrong.mScoringInfo.mTrackName.decode("utf-8", "replace")
        self.assertEqual(misread, "uit de la Sarthe")   # "Circuit de la Sarthe"

    def test_a_padded_buffer_still_picks_the_right_layout(self):
        data, _ = build_buffers(pack=4)
        padded = data + b"\x00" * (77824 - len(data))
        right, _ = LmuSharedMemorySource.score_layout(padded, LAYOUTS[4])
        wrong, _ = LmuSharedMemorySource.score_layout(padded, LAYOUTS[8])
        self.assertGreater(right, wrong)


if __name__ == "__main__":
    unittest.main()
