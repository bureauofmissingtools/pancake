import assert from "node:assert/strict";
import { test } from "node:test";
import { shardTest } from "./browser-shards.mjs";

test("distribute even dynamically generated Chromium cases once, preserving arguments", () => {
    const cases = Array.from({length: 154}, (_, id) => [id, {timeout: 100}, () => id]);
    for (const count of [1, 2, 3, 4]) {
        const seen = [];
        for (let i = 0; i < count; i++) {
            const selected = [];
            const register = shardTest((...args) => selected.push(args), `${i}/${count}`);
            for (const args of cases) register(...args);
            assert.ok(selected.length >= Math.floor(cases.length / count));
            seen.push(...selected);
        }
        assert.deepEqual(seen.sort(([a], [b]) => a - b), cases);
    }
    const register = () => {};
    assert.equal(shardTest(register), register);
    for (const bad of ["", "1/1", "0/0", "1/-1", "-1/2", "NaN/3", "2/3x", "3/3"]) {
        assert.throws(() => shardTest(register, bad), /shard/);
    }
});
