"""Guards for "who said what", round 6 (2026-09-13): the driver flags, the settings, the
window rows that appear only when the tick box is on, the word-by-word speaker
assignment, the pyannote-style grouping in assets/speakers_tool.py, and the model row.
Same conventions as test_launcher.py; nothing appears on screen and nothing of the
owner's is touched (APPDATA and the model folder are overridden)."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from docling_launcher import docling_cli, models, settings as settings_module  # noqa: E402
from docling_launcher.constants import MODELS, SPEAKER_ENGINES, SPEECH_LANGUAGES  # noqa: E402
from docling_launcher.docling_cli import ConversionOptions  # noqa: E402
from test_launcher import WindowFixture  # noqa: E402

ASSETS = ROOT / "src" / "docling_launcher" / "assets"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ASSETS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FlagTests(unittest.TestCase):
    """The driver is told the language, the engine and the head count - for media only."""

    def test_media_carries_the_launcher_flags_first(self):
        options = ConversionOptions(speech_language="fr", video_speakers=True, speaker_engine="best", speaker_count=4)
        plan = docling_cli.build_command_plan([Path("meeting.mp4")], Path("o"), options)
        after_convert = plan.command[plan.command.index("convert") + 1:plan.command.index("convert") + 7]
        self.assertEqual(after_convert, ["--launcher-language", "fr", "--launcher-speakers", "best", "--launcher-people", "4"])
        self.assertIn("--video-diarization", plan.command)
        docs = docling_cli.build_command_plan([Path("a.pdf")], Path("o"), options)
        self.assertFalse(any(arg.startswith("--launcher-") for arg in docs.command), "documents never see them")

    def test_defaults_send_the_engine_but_no_count_and_no_language(self):
        plan = docling_cli.build_command_plan([Path("talk.mp3")], Path("o"), ConversionOptions())
        self.assertIn("--launcher-speakers", plan.command)
        self.assertEqual(plan.command[plan.command.index("--launcher-speakers") + 1], "best")
        self.assertNotIn("--launcher-people", plan.command)
        self.assertNotIn("--launcher-language", plan.command)
        quiet = docling_cli.build_command_plan([Path("talk.mp3")], Path("o"), ConversionOptions(video_speakers=False, speech_language="en"))
        self.assertNotIn("--launcher-speakers", quiet.command)
        self.assertEqual(quiet.command[quiet.command.index("--launcher-language") + 1], "en")

    def test_settings_normalise_the_new_fields(self):
        raw = {"speaker_engine": "magic", "speaker_count": "abc", "speech_language": "klingon"}
        loaded = settings_module.LauncherSettings.from_dict(raw) if hasattr(settings_module.LauncherSettings, "from_dict") else None
        if loaded is None:
            with tempfile.TemporaryDirectory() as tmp:
                os.environ["APPDATA"] = tmp
                (Path(tmp) / "DoclingLauncher").mkdir()
                (Path(tmp) / "DoclingLauncher" / "settings.json").write_text(json.dumps(raw), encoding="utf-8")
                loaded = settings_module.LauncherSettings.load()
        self.assertEqual(loaded.speaker_engine, "best")
        self.assertEqual(loaded.speaker_count, 0)
        self.assertEqual(loaded.speech_language, "")
        options = loaded.conversion_options()
        self.assertEqual((options.speaker_engine, options.speaker_count, options.speech_language), ("best", 0, ""))

    def test_every_language_and_engine_has_a_label(self):
        self.assertEqual(SPEECH_LANGUAGES[0][0], "", "the first choice is the guess")
        self.assertTrue(all(name for _, name in SPEECH_LANGUAGES))
        self.assertEqual([e for e, _ in SPEAKER_ENGINES], ["best", "docling"])


class WordAssignmentTests(unittest.TestCase):
    """The driver's assign_speakers_by_word, on stand-in items shaped like Docling's."""

    class Word:
        def __init__(self, text, start, end):
            self.text, self.start_time, self.end_time = text, start, end

    class Item:
        def __init__(self, text, start, end, words=None, speaker=None):
            self.text, self.start_time, self.end_time, self.words, self.speaker = text, start, end, words, speaker

        def model_copy(self, update):
            copy = WordAssignmentTests.Item(self.text, self.start_time, self.end_time, self.words, self.speaker)
            for key, value in update.items():
                setattr(copy, key, value)
            return copy

    class Segment:
        def __init__(self, start, end, speaker):
            self.start_time, self.end_time, self.speaker = start, end, speaker

    class Diarization:
        def __init__(self, segments):
            self.segments = segments

    def setUp(self):
        self.tool = _load("convert_tool")

    def test_a_sentence_is_cut_where_the_speaker_changes(self):
        W, I, S = self.Word, self.Item, self.Segment
        words = [W(" On", 0.0, 0.3), W(" a", 0.3, 0.5), W(" décidé.", 0.5, 1.0), W(" Oui,", 1.2, 1.5), W(" oui.", 1.5, 1.9),
                 W(" Mais", 2.1, 2.4), W(" ici", 2.4, 2.8)]
        item = I("On a décidé. Oui, oui. Mais ici", 0.0, 2.8, words)
        turns = self.Diarization([S(0.0, 1.05, "SPEAKER_00"), S(1.1, 2.0, "SPEAKER_01"), S(2.05, 3.0, "SPEAKER_00")])
        out = self.tool.assign_speakers_by_word([item], turns)
        self.assertEqual([(o.speaker, o.text) for o in out],
                         [("SPEAKER_00", "On a décidé."), ("SPEAKER_01", "Oui, oui."), ("SPEAKER_00", "Mais ici")])
        self.assertEqual((out[1].start_time, out[1].end_time), (1.2, 1.9))

    def test_a_lone_short_word_stays_with_its_neighbours(self):
        W, I, S = self.Word, self.Item, self.Segment
        words = [W(" Les", 0.0, 0.3), W(" axes", 0.3, 0.5), W(" sont", 0.5, 0.7), W(" là.", 0.7, 1.0)]
        # the segmentation flickers to the other voice for one 0.2 s word
        turns = self.Diarization([S(0.0, 0.5, "SPEAKER_00"), S(0.5, 0.7, "SPEAKER_01"), S(0.7, 1.0, "SPEAKER_00")])
        out = self.tool.assign_speakers_by_word([I("Les axes sont là.", 0.0, 1.0, words)], turns)
        self.assertEqual([(o.speaker, o.text) for o in out], [("SPEAKER_00", "Les axes sont là.")])

    def test_words_in_a_gap_go_to_the_nearest_turn_and_never_lose_their_speaker(self):
        W, I, S = self.Word, self.Item, self.Segment
        words = [W(" Bon.", 0.0, 0.4), W(" Alors", 3.0, 3.3), W(" voilà.", 3.3, 3.8)]
        turns = self.Diarization([S(0.0, 0.5, "SPEAKER_00"), S(3.5, 4.0, "SPEAKER_01")])
        out = self.tool.assign_speakers_by_word([I("Bon. Alors voilà.", 0.0, 3.8, words)], turns)
        self.assertEqual([(o.speaker, o.text) for o in out], [("SPEAKER_00", "Bon."), ("SPEAKER_01", "Alors voilà.")])
        self.assertTrue(all(o.speaker for o in out))

    def test_a_cut_inside_a_phrase_moves_back_to_the_phrase_start(self):
        """The owner's meeting at 0:33: the listener began "parce que si je ne trompe pas"
        over the presenter's last words; the voice change was heard only from "trompe"."""
        W, I, S = self.Word, self.Item, self.Segment
        words = [W(" donc", 30.7, 30.9), W(" on", 30.9, 31.0), W(" cote", 31.0, 31.4), W(" d'après", 31.4, 31.8),
                 W(" ces", 31.8, 32.0), W(" axes", 32.0, 32.4),
                 W(" parce", 32.4, 32.6), W(" que", 32.6, 32.8), W(" si", 32.8, 33.0), W(" je", 33.0, 33.3), W(" ne", 33.3, 33.6),
                 W(" trompe", 33.6, 33.9), W(" pas", 33.9, 34.1), W(" avant", 34.1, 34.5), W(" mes", 34.5, 34.8), W(" vacances", 34.8, 35.5)]
        self.tool.PHRASE_STARTS.clear()
        self.tool.PHRASE_STARTS.update({id(words[0]), id(words[6])})  # Whisper's phrases began at "donc" and "parce"
        turns = self.Diarization([S(25.6, 33.6, "SPEAKER_00"), S(33.6, 37.8, "SPEAKER_02")])
        out = self.tool.assign_speakers_by_word([I("...", 30.7, 35.5, words)], turns)
        self.assertEqual([(o.speaker, o.text) for o in out],
                         [("SPEAKER_00", "donc on cote d'après ces axes"), ("SPEAKER_02", "parce que si je ne trompe pas avant mes vacances")])
        # too far back to be the same phrase: the cut stays where the voice changed
        self.tool.PHRASE_STARTS.clear()
        self.tool.PHRASE_STARTS.add(id(words[0]))
        out = self.tool.assign_speakers_by_word([I("...", 30.7, 35.5, words)], turns)
        self.assertEqual(out[0].text, "donc on cote d'après ces axes parce que si je ne")
        # a short interjection between the phrase start and the change is not swallowed
        self.tool.PHRASE_STARTS.update({id(words[6])})
        turns = self.Diarization([S(25.6, 32.8, "SPEAKER_00"), S(32.8, 33.3, "SPEAKER_01"), S(33.3, 37.8, "SPEAKER_02")])
        out = self.tool.assign_speakers_by_word([I("...", 30.7, 35.5, words)], turns)
        self.assertEqual([o.speaker for o in out], ["SPEAKER_00", "SPEAKER_01", "SPEAKER_02"])
        self.tool.PHRASE_STARTS.clear()

    def test_a_word_without_length_keeps_ten_milliseconds(self):
        W, I, S = self.Word, self.Item, self.Segment
        words = [W(" Voilà.", 5.0, 5.0)]  # Whisper does this now and then; Docling refuses end == start
        turns = self.Diarization([S(4.0, 6.0, "SPEAKER_01")])
        out = self.tool.assign_speakers_by_word([I("Voilà.", 5.0, 5.0, words)], turns)
        self.assertEqual(len(out), 1)
        self.assertGreater(out[0].end_time, out[0].start_time)

    def test_without_word_times_docling_rule_stands(self):
        I, S = self.Item, self.Segment
        turns = self.Diarization([S(0.0, 1.0, "SPEAKER_00"), S(1.0, 4.0, "SPEAKER_01")])
        out = self.tool.assign_speakers_by_word([I("Une phrase entière.", 0.5, 3.0, words=None)], turns)
        self.assertEqual([(o.speaker, o.text) for o in out], [("SPEAKER_01", "Une phrase entière.")])
        self.assertEqual(self.tool.assign_speakers_by_word(["x"], self.Diarization([])), ["x"], "no turns: untouched")


class PipelineContractTests(unittest.TestCase):
    """The driver replaces four names inside Docling's own video pipeline. A stand-in cannot
    notice when a Docling update changes how the pipeline calls them: 2026-12-02 Docling 2.154
    gave `_extract_audio` a third argument (its ffmpeg runner), the replacement took two, and
    every recording with "who said what" failed after 7 s with "takes 2 positional arguments
    but 3 were given" - while all 92 guards stayed green. So this runs against the REAL
    installed Docling: the replacements are called with exactly the arguments the pipeline
    code itself passes."""

    NAMES = ("_extract_audio", "_merge_into_sentences", "diarize", "assign_speakers")

    def setUp(self):
        from docling.pipeline import video_pipeline
        self.module = video_pipeline
        self.saved = {name: getattr(video_pipeline, name) for name in self.NAMES}
        self.tool = _load("convert_tool")

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(self.module, name, value)

    def test_the_audio_step_takes_every_argument_docling_gives_it(self):
        import inspect
        real = self.saved["_extract_audio"]
        count = len(inspect.signature(real).parameters)
        seen = []

        def recorder(*args):
            seen.append(args)
            return True
        recorder.__signature__ = inspect.signature(real)
        self.module._extract_audio = recorder
        self.tool._patch_speakers("docling", 0)   # "docling" engine: no helper thread, no models
        arguments = [Path(f"video{n}.mp4") if n == 0 else Path(f"audio{n}.wav") if n == 1 else object() for n in range(count)]
        self.assertTrue(self.module._extract_audio(*arguments), "the answer of the real step goes back")
        self.assertEqual(seen, [tuple(arguments)], "every argument reaches Docling's own step, unchanged")

    def test_the_other_replacements_accept_the_calls_the_pipeline_makes(self):
        import inspect
        import re
        self.tool._patch_speakers("docling", 0)
        source = inspect.getsource(self.module.VideoPipeline)
        # the calls as the pipeline writes them: diarize(wav, accelerator_device=...), assign_speakers(items, diarization), _merge_into_sentences(items)
        self.assertRegex(source, r"diarize\(\s*wav_path,\s*accelerator_device=")
        self.assertRegex(source, r"assign_speakers\(\s*transcript_items,\s*diarization\s*\)")
        self.assertRegex(source, r"_merge_into_sentences\(transcript_items\)")
        inspect.signature(self.module.diarize).bind(Path("a.wav"), accelerator_device="cpu")
        inspect.signature(self.module.assign_speakers).bind([], object())
        inspect.signature(self.module._merge_into_sentences).bind([])
        self.assertIsNone(re.search(r"diarize\([^)]*num_speakers", source), "a new argument the replacement may not know")


class DescribeFromDiskTests(unittest.TestCase):
    """The describe pass loads a model it already has from its folder and never asks the
    hub (2026-12-10). Docling's own downloader fetches the WHOLE repository, and the small
    model's repository carries 2.9 GB of other runtimes' files that the launcher
    deliberately never downloads: one run wrote 24 of them and took 158 s to start. The
    "use the cache only" switch is no way round it (the library then refuses: "cached
    snapshot is incomplete, 24 files missing"); telling Docling where the model is, is.
    Runs in a fresh interpreter with the REAL installed Docling classes."""

    REPO = "HuggingFaceTB/SmolVLM-256M-Instruct"
    SHA = "d039ab0d4b9311b617e8ffec1d06c8464364aeb3"

    def _fake_cache(self, root: Path, complete: bool = True) -> Path:
        hub = root / "hub"
        folder = hub / ("models--" + self.REPO.replace("/", "--"))
        (folder / "refs").mkdir(parents=True)
        (folder / "refs" / "main").write_text(self.SHA, encoding="utf-8")
        (folder / "snapshots" / self.SHA).mkdir(parents=True)
        (folder / "blobs").mkdir()
        if complete:
            (folder / "snapshots" / self.SHA / "model.safetensors").write_bytes(b"x")
        return hub

    def test_the_cache_folder_is_found_without_the_model_library(self):
        tool = _load("convert_tool")
        saved = {k: os.environ.get(k) for k in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "HF_HOME", "XDG_CACHE_HOME")}
        try:
            for k in saved:
                os.environ.pop(k, None)
            self.assertEqual(tool._hub_cache_dir(), Path.home() / ".cache" / "huggingface" / "hub")
            os.environ["HF_HOME"] = r"C:\somewhere"
            self.assertEqual(tool._hub_cache_dir(), Path(r"C:\somewhere") / "hub")
            os.environ["HF_HUB_CACHE"] = r"D:\models"
            self.assertEqual(tool._hub_cache_dir(), Path(r"D:\models"), "the most specific variable wins")
        finally:
            for k, v in saved.items():
                os.environ.pop(k, None)
                if v is not None:
                    os.environ[k] = v

    def test_a_complete_download_counts_as_here_and_a_missing_or_unfinished_one_does_not(self):
        tool = _load("convert_tool")
        saved = os.environ.get("HF_HUB_CACHE")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                hub = self._fake_cache(Path(tmp))
                os.environ["HF_HUB_CACHE"] = str(hub)
                self.assertTrue(tool._cached(self.REPO))
                self.assertEqual(tool._local_snapshot(self.REPO), hub / ("models--" + self.REPO.replace("/", "--")) / "snapshots" / self.SHA)
                self.assertIsNone(tool._local_snapshot("someone/else"), "a model that was never downloaded")
            with tempfile.TemporaryDirectory() as tmp:
                os.environ["HF_HUB_CACHE"] = str(self._fake_cache(Path(tmp), complete=False))
                self.assertFalse(tool._cached(self.REPO), "no weights yet")
            with tempfile.TemporaryDirectory() as tmp:
                hub = self._fake_cache(Path(tmp))
                os.environ["HF_HUB_CACHE"] = str(hub)
                (hub / ("models--" + self.REPO.replace("/", "--")) / "blobs" / "abc.incomplete").write_bytes(b"x")
                self.assertFalse(tool._cached(self.REPO), "a download that did not finish")
        finally:
            os.environ.pop("HF_HUB_CACHE", None)
            if saved is not None:
                os.environ["HF_HUB_CACHE"] = saved

    def test_docling_still_loads_a_model_from_artifacts_path_plus_repo_cache_folder(self):
        """The contract the fix stands on: if Docling changes how it joins the two, this
        goes red before a describe run quietly starts downloading again."""
        import inspect
        from docling.models.stages.picture_description import picture_description_vlm_model as module
        source = inspect.getsource(module.PictureDescriptionVlmModel.__init__)
        self.assertRegex(source, r"Path\(artifacts_path\)\s*/\s*self\.options\.repo_cache_folder")
        self.assertRegex(source, r"AutoProcessor\.from_pretrained\(artifacts_path\)")

    def _run_describe(self, hub: Path) -> dict:
        """describe('small') in a fresh interpreter with the model class replaced by a
        recorder: what would Docling have been told?"""
        script = (
            "import importlib.util, json, os, sys, tempfile\n"
            "from PIL import Image\n"
            f"spec = importlib.util.spec_from_file_location('convert_tool', r'{ASSETS / 'convert_tool.py'}')\n"
            "tool = importlib.util.module_from_spec(spec); spec.loader.exec_module(tool)\n"
            "from docling.models.stages.picture_description import picture_description_vlm_model as module\n"
            "from docling.datamodel.pipeline_options import PictureDescriptionVlmOptions\n"
            "told = {}\n"
            "class Stop(Exception): pass\n"
            "class Recorder:\n"
            "    def __init__(self, enabled, enable_remote_services, artifacts_path, options, accelerator_options):\n"
            "        told['artifacts_path'] = None if artifacts_path is None else str(artifacts_path)\n"
            "        told['repo_cache_folder'] = options.repo_cache_folder\n"
            "        told['repo_id'] = options.repo_id\n"
            "        told['real_options'] = isinstance(options, PictureDescriptionVlmOptions)\n"
            "        raise Stop()\n"
            "module.PictureDescriptionVlmModel = Recorder\n"
            "work = tempfile.mkdtemp()\n"
            "Image.new('RGB', (8, 8), 'white').save(os.path.join(work, 'p.png'))\n"
            "open(os.path.join(work, 'a.md'), 'w').write('![Image](p.png)\\n')\n"
            "try:\n"
            "    tool.describe('small', 2, [os.path.join(work, 'a.md')])\n"
            "except Stop:\n"
            "    pass\n"
            "print('TOLD=' + json.dumps(told))\n"
        )
        env = os.environ.copy()
        env.pop("HF_HUB_OFFLINE", None)
        env["HF_HUB_CACHE"] = str(hub)
        env["PYTHONIOENCODING"] = "utf-8"
        done = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", script], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=env, timeout=180, creationflags=0x08000000)
        line = next((l for l in done.stdout.splitlines() if l.startswith("TOLD=")), None)
        self.assertIsNotNone(line, done.stdout[-500:] + done.stderr[-900:])
        return json.loads(line[5:])

    def test_a_model_that_is_here_is_handed_to_docling_by_its_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub = self._fake_cache(Path(tmp))
            told = self._run_describe(hub)
            snapshot = hub / ("models--" + self.REPO.replace("/", "--")) / "snapshots" / self.SHA
        self.assertTrue(told["real_options"], "still Docling's own options class")
        self.assertEqual(told["repo_id"], self.REPO)
        self.assertIsNotNone(told["artifacts_path"], "told where the model is, so its downloader is never used")
        self.assertEqual(Path(told["artifacts_path"]) / told["repo_cache_folder"], snapshot, "exactly the snapshot folder")

    def test_a_model_that_is_not_here_yet_is_left_to_docling_to_fetch(self):
        with tempfile.TemporaryDirectory() as tmp:
            told = self._run_describe(Path(tmp) / "empty_hub")
        self.assertIsNone(told["artifacts_path"])
        self.assertEqual(told["repo_cache_folder"], self.REPO.replace("/", "--"), "Docling's own folder name")


class GroupingTests(unittest.TestCase):
    """assets/speakers_tool.py without its models: the grouping and the time line."""

    def setUp(self):
        try:
            import numpy  # noqa: F401
            import sklearn  # noqa: F401
        except ImportError:
            self.skipTest("numpy/scikit-learn are Docling's; the tool runs in its environment")
        self.tool = _load("speakers_tool")

    def _voices(self, count, per_voice, seed=1):
        import numpy as np
        rng = np.random.default_rng(seed)
        centres = rng.normal(size=(count, 32))
        shared = rng.normal(size=32) * 3  # the "room": one strong component in every fingerprint
        vectors = [shared + centres[k] + rng.normal(scale=0.35, size=32) for k in range(count) for _ in range(per_voice)]
        return np.array(vectors, dtype="float32"), [k for k in range(count) for _ in range(per_voice)]

    def test_the_number_of_voices_is_found_and_the_groups_are_right(self):
        from sklearn.metrics import adjusted_rand_score
        for count in (1, 2, 3, 4):
            vectors, truth = self._voices(count, 60)
            labels = self.tool.cluster(vectors)
            self.assertEqual(len(set(labels.tolist())), count, f"{count} voices")
            self.assertGreater(adjusted_rand_score(truth, labels), 0.95)

    def test_a_known_head_count_is_honoured_and_labels_start_at_first_speaker(self):
        vectors, _ = self._voices(3, 40)
        labels = self.tool.cluster(vectors, num_speakers=2)
        self.assertEqual(len(set(labels.tolist())), 2)
        self.assertEqual(labels[0], 0, "SPEAKER_00 is whoever speaks first")
        self.assertEqual(len(self.tool.cluster(vectors[:2])), 2)
        self.assertEqual(len(set(self.tool.cluster(vectors[:2]).tolist())), 1, "too few fingerprints: one voice")

    def test_window_verdicts_become_turns_per_speaker(self):
        import numpy as np

        class Seg:  # the few numbers turns() reads from the segmentation model
            step, field_step, field, sample_rate = 16000, 270, 991, 16000

            def frame_time(self, frame):
                return (frame * self.field_step + self.field / 2) / self.sample_rate

        seg = Seg()
        frames = 589
        activity = np.zeros((3, frames, 3), dtype=np.float32)
        activity[:, : frames // 2, 0] = 1     # local voice 0 speaks the first half of every window
        activity[:, frames // 2:, 1] = 1      # local voice 1 the second half
        pairs = [(w, j) for w in range(3) for j in range(2)]
        labels = np.array([0, 1] * 3)
        turns = self.tool.turns(activity, pairs, labels, seg, total_samples=12 * 16000)
        speakers = sorted({who for _, _, who in turns})
        self.assertEqual(speakers, ["SPEAKER_00", "SPEAKER_01"])
        self.assertTrue(all(b - a >= self.tool.MIN_DURATION_ON for a, b, _ in turns))
        self.assertTrue(all(0 <= a < b <= 12.5 for a, b, _ in turns), turns)

    def test_models_present_needs_both_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertFalse(self.tool.models_present(folder))
            (folder / self.tool.SEGMENTATION_FILE).write_bytes(b"x")
            self.assertFalse(self.tool.models_present(folder))
            (folder / self.tool.EMBEDDING_FILE).write_bytes(b"x")
            self.assertTrue(self.tool.models_present(folder))


class ModelRowTests(unittest.TestCase):
    """The who-said-what models have a row of their own, checked offline without the hub."""

    def test_the_row_exists_and_follows_the_best_engine(self):
        row = next((m for m in MODELS if m[1] == "speakers:pyannote3"), None)
        self.assertIsNotNone(row)
        self.assertEqual(row[3], "video_speakers:best")
        status = models.ModelStatus(row[0], row[1], row[2], row[3], row[4], "pyannote3+wespeaker", "2026-09-13", None, None, "current")
        self.assertEqual(status.installed_text, "pyannote3+wespeaker")

    def test_models_tool_reports_missing_then_present(self):
        python = docling_cli.resolve_python()
        if not python:
            self.skipTest("Docling's python is not here")
        spec = json.dumps([["Who said what", "speakers:pyannote3", "release", 0.03]])
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, DOCLING_LAUNCHER_SPEAKER_MODELS=tmp, PYTHONIOENCODING="utf-8")
            out = subprocess.run([str(python), str(ASSETS / "models_tool.py"), "check-offline", spec, "-"],
                                 capture_output=True, text=True, env=env, timeout=120)
            row = json.loads(out.stdout.strip().splitlines()[-1])
            self.assertEqual(row["state"], "missing", out.stdout + out.stderr)
            for name in ("pyannote-segmentation-3.0.onnx", "wespeaker-resnet34-LM.onnx"):
                (Path(tmp) / name).write_bytes(b"0" * 2048)
            out = subprocess.run([str(python), str(ASSETS / "models_tool.py"), "check-offline", spec, "-"],
                                 capture_output=True, text=True, env=env, timeout=120)
            row = json.loads(out.stdout.strip().splitlines()[-1])
            self.assertEqual(row["state"], "current")
            self.assertEqual(row["installed_sha"], "pyannote3+wespeaker")
            self.assertTrue(row["installed_on"])


class WindowTests(WindowFixture):
    """The rows appear only while "Who said what" is ticked; presets carry the choices."""

    def test_engine_and_count_rows_follow_the_tick_box(self):
        app = self.app
        app.video_speakers_var.set(True)
        app._sync_speakers_state()
        self.assertTrue(app.speaker_engine_box.winfo_manager(), "engine row shown while ticked")
        self.assertTrue(app.speaker_count_box.winfo_manager())
        app.video_speakers_var.set(False)
        app._sync_speakers_state()
        self.assertFalse(app.speaker_engine_box.winfo_manager(), "hidden, not greyed, when it cannot matter")
        self.assertFalse(app.speaker_count_box.winfo_manager())
        app.video_speakers_var.set(True)
        app._sync_speakers_state()
        self.assertTrue(app.speaker_engine_box.winfo_manager(), "and back")

    def test_choices_reach_the_command_and_the_saved_settings(self):
        app = self.app
        app.video_speakers_var.set(True)
        app.speaker_engine_var.set("docling")
        app.speaker_count_var.set(3)
        app.speech_language_var.set("fr")
        options = app._settings_from_vars().conversion_options()
        self.assertEqual((options.speaker_engine, options.speaker_count, options.speech_language), ("docling", 3, "fr"))
        self.assertTrue(app._ability_enabled("video_speakers:docling"))
        self.assertFalse(app._ability_enabled("video_speakers:best"), "the best engine's models are not needed now")
        app.speaker_engine_var.set("best")
        self.assertTrue(app._ability_enabled("video_speakers:best"))
        app.video_speakers_var.set(False)
        self.assertFalse(app._ability_enabled("video_speakers:best"), "unticked: no engine needs its models")


if __name__ == "__main__":
    unittest.main()
