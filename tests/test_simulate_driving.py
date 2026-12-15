"""The 3D video of CAM03 is rendered once from exported paths; the live simulator
must replay exactly the same paths every cycle, or the boxes won't match the picture."""
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "simulate_driving", Path(__file__).resolve().parent.parent / "tools" / "simulate_driving.py")
sim = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sim)


def test_replayed_cycle_matches_export(tmp_path):
    path = tmp_path / "traj.json"
    sim.export_trajectories(path)
    frames = json.loads(path.read_text())["frames"]
    world = sim.World(seed=1, first_id=1 + 3 * 10000)       # 4th cycle: new ids, same script
    for k in range(len(frames)):
        world.step(k * sim.DT)
        if k in (0, 500, 1100, len(frames) - 1):
            live = {c.tid - world.first_id: (round(c.x, 3), round(c.y, 3)) for c in world.cars}
            assert live == {c[0]: (c[3], c[4]) for c in frames[k]}


def test_only_cars_with_a_box_are_seen():
    world = sim.World(seed=1, first_id=101)
    for k in range(200):
        world.step(k * sim.DT)
    local = [c.tid - world.first_id for c in world.cars]
    boxes = {str(local[0]): [10, 10, 50, 40]}
    seen = world.visible_tracks(16.0, boxes)
    assert [v.track_id for v in seen] == [world.cars[0].tid]
    assert seen[0].bbox == [10, 10, 50, 40]
