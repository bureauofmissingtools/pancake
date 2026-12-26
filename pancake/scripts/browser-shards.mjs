// Node's --test-shard partitions files. The browser cases share one fixture module.
export function shardTest(register, shard) {
    if (shard === undefined) return register;
    const match = /^(\d+)\/(\d+)$/.exec(shard);
    const index = Number(match?.[1]);
    const count = Number(match?.[2]);
    if (!Number.isSafeInteger(count) || !Number.isSafeInteger(index) || index >= count) {
        throw new Error(`Invalid browser shard ${shard}`);
    }
    let ordinal = 0;
    return (...args) => {
        if (ordinal++ % count === index) return register(...args);
    };
}
