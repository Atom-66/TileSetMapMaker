import unittest

from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.animation import (
    AnimationDefinition,
    AnimationFrame,
    AnimationScheduler,
)
from tileset_map_maker.models.layer import MapItem


class TestTileAnimation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_animation_definition_round_trip(self):
        definition = AnimationDefinition(
            enabled=True,
            frames=[
                AnimationFrame(asset_id="sheet", source_x=0, source_y=0, source_w=32, source_h=32, duration_ms=100),
                AnimationFrame(asset_id="sheet", source_x=32, source_y=0, source_w=32, source_h=32, duration_ms=150),
            ],
            playback_mode="loop",
            sync_mode="global",
        )
        restored = AnimationDefinition.from_dict(definition.to_dict())
        self.assertTrue(restored.enabled)
        self.assertEqual(restored.frame_count, 2)
        self.assertEqual(restored.frames[1].source_x, 32)
        self.assertEqual(restored.frames[1].duration_ms, 150)

    def test_map_item_animation_round_trip(self):
        item = MapItem(
            asset_id="sheet",
            col=2,
            row=3,
            source_w=32,
            source_h=32,
            animation={
                "enabled": True,
                "frames": [{"asset_id": "sheet", "source_x": 32, "source_y": 0, "source_w": 32, "source_h": 32, "duration_ms": 200}],
            },
        )
        restored = MapItem.from_dict(item.to_dict())
        self.assertTrue(restored.animation["enabled"])
        self.assertEqual(restored.animation["frames"][0]["source_x"], 32)

    def test_shared_scheduler_manual_and_once_modes(self):
        scheduler = AnimationScheduler()
        definition = AnimationDefinition(
            enabled=True,
            frames=[
                AnimationFrame(duration_ms=100),
                AnimationFrame(duration_ms=100),
            ],
            playback_mode="once",
            sync_mode="global",
        )
        definition.manual_frame = 1
        self.assertEqual(scheduler.frame_index(definition, key=(1, 1)), 1)
        definition.manual_frame = None
        scheduler.stop()
        scheduler.set_preview_frame(0)
        self.assertEqual(scheduler.frame_index(definition, key=(1, 1)), 0)
        scheduler._timer.stop()


if __name__ == "__main__":
    unittest.main()
