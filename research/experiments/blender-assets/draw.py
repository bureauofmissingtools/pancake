"""Private sampling and replay for Blender review batches."""

from hashlib import sha256
import json
from pathlib import Path
from random import Random
from secrets import token_hex
from tempfile import TemporaryDirectory


POOL = Path(__file__).with_name("prompt-pool.json")
DRAWS_PER_POOL = 10


def load_pool():
    data = POOL.read_bytes()
    pool = json.loads(data)
    if not isinstance(pool, dict) or len(pool) != 10 or any(
        not isinstance(group, list) or len(group) != DRAWS_PER_POOL for group in pool.values()
    ):
        raise ValueError("Expected ten archetypes with ten prompts each")
    prompts = [prompt for group in pool.values() for prompt in group]
    if any(not isinstance(p, str) or not p.strip() for p in prompts) or len(set(prompts)) != 100:
        raise ValueError("Expected 100 distinct nonempty prompts")
    return pool, sha256(data).hexdigest()


def sample(remaining, seed):
    rng = Random(seed)
    cases = []
    for archetype, prompts in remaining.items():
        prompt = prompts.pop(rng.randrange(len(prompts)))
        cases.append(dict(archetype=archetype, prompt=prompt, seed=rng.randrange(2**31)))
    rng.shuffle(cases)
    return cases


def draw(root, trial, revision):
    if trial < 1 or not revision.strip():
        raise ValueError("Expected a positive trial number and a generator revision")
    pool, digest = load_pool()
    root = root.resolve()
    # Replay only completed draws. Each new draw gets fresh independent
    # randomness, so a receipt never determines the next trial's prompts.
    remaining = {key: group.copy() for key, group in pool.items()}
    for i in range(1, trial):
        record = json.loads((root / f"trial-{i:02d}/draw.json").read_text())
        if (record["pool_sha256"] != digest or record["trial"] != i
                or sample(remaining, record["draw_seed"]) != record["cases"]):
            raise ValueError(f"Pool or draw history changed at trial {i}")
        if i % DRAWS_PER_POOL == 0:
            remaining = {key: group.copy() for key, group in pool.items()}
    folder = root / f"trial-{trial:02d}"
    if folder.exists():
        saved = json.loads((folder / "draw.json").read_text())
        if (saved["revision"] != revision or saved["pool_sha256"] != digest or saved["trial"] != trial
                or sample(remaining, saved["draw_seed"]) != saved["cases"]):
            raise ValueError("This trial is already frozen with a different revision, pool or draw")
        return folder

    seed = token_hex(16)
    cases = sample(remaining, seed)
    receipt = dict(trial=trial, revision=revision, pool_sha256=digest, draw_seed=seed, cases=cases)
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root) as staging:
        (Path(staging) / "draw.json").write_text(json.dumps(receipt, indent=2) + "\n")
        Path(staging).rename(folder)
    return folder
