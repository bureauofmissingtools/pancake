// Bump the schema when the Spark worker layout or rendering settings change.
const LIMIT = 5 * 1024 ** 3;
let connection;
let budget = LIMIT;

function database() {
  return connection ??= new Promise((resolve, reject) => {
    const request = indexedDB.open("stackroom-spark", 1);
    request.onupgradeneeded = () => {
      const db = request.result;
      for (const name of [...db.objectStoreNames]) db.deleteObjectStore(name);
      db.createObjectStore("data");
      db.createObjectStore("lru");
    };
    request.onsuccess = () => {
      const db = request.result;
      db.onversionchange = () => db.close();
      resolve(db);
    };
    request.onerror = request.onblocked = reject;
  }).catch(() => {
    budget = 0;
    return null;
  });
}

// Keep just sizes in insertion order, separate from the multi-MB arrays.
// Read-modify-write in one transaction so multiple tabs share one budget.
async function update(keys, value, bytes) {
  const db = await database();
  if (!db) return;
  if (bytes > budget) return;
  const tx = db.transaction(["lru", "data"], "readwrite", { durability: "relaxed" });
  // An abort rolls back both stores. Leave room for subsequent writes
  // when the browser grants less than the normal budget.
  tx.onabort = () => {
    if (tx.error?.name === "QuotaExceededError") budget = Math.floor(budget / 2);
  };
  const lru = tx.objectStore("lru");
  const data = tx.objectStore("data");
  const request = lru.get("sizes");
  request.onsuccess = () => {
    const sizes = request.result ?? new Map();
    for (const key of keys) {
      const size = bytes ?? sizes.get(key);
      if (!size) continue;
      sizes.delete(key);
      sizes.set(key, size);
    }
    if (bytes) {
      let total = 0;
      for (const size of sizes.values()) total += size;
      for (const [key, size] of sizes) {
        if (total <= budget) break;
        data.delete(key);
        sizes.delete(key);
        total -= size;
      }
      data.put(value, keys[0]);
    }
    lru.put(sizes, "sizes");
  };
}

function byteSize(value) {
  if (typeof value === "string") return value.length * 2;
  if (value instanceof Blob) return value.size;
  if (ArrayBuffer.isView(value)) return value.byteLength;
  if (value && typeof value === "object") return Object.values(value).reduce((n, v) => n + byteSize(v), 0);
  return 8;
}

export function save(key, value) {
  const bytes = byteSize(value) + key.length * 2 + 1024;
  if (bytes <= budget) update([key], value, bytes).catch(() => {});
}

export async function readMany(keys) {
  try {
    const db = await database();
    if (!db || !keys.length) return [];
    const store = db.transaction("data").objectStore("data");
    const values = await Promise.all(keys.map(key => new Promise((resolve, reject) => {
      const request = store.get(key);
      request.onsuccess = () => resolve(request.result);
      request.onerror = reject;
    })));
    const hits = keys.filter((_, i) => values[i]);
    if (hits.length) update(hits).catch(() => {});
    return values;
  } catch {
    return []; // Site storage disabled, cleared, or unavailable.
  }
}

export async function read(key) {
  return (await readMany([key]))[0];
}

// The RAD converter emits extended splats without SH codebooks. Store the
// large Uint32Arrays as one immutable Blob so reads run in parallel without
// deserializing hundreds of MB of structured clones on the main thread.
export function savePage(key, data, encoding, numSh) {
  if (!budget) return;
  const { numSplats, extArrays, extra } = data;
  const arrays = [...extArrays, extra.lodTree, extra.sh1, extra.sh2, extra.sh3a, extra.sh3b];
  const lengths = arrays.map(array => array?.length ?? 0);
  save(key, { numSplats, encoding, numSh, lengths, blob: new Blob(arrays.filter(Boolean)) });
}

export async function unpack(page) {
  if (!page) return;
  try {
    const { numSplats, numSh, encoding, lengths, blob } = page;
    const buffer = await blob.arrayBuffer();
    let offset = 0;
    const [a, b, tree, sh1, sh2, sh3a, sh3b] = lengths.map(length => {
      if (!length) return;
      const array = new Uint32Array(buffer, offset, length);
      offset += array.byteLength;
      return array;
    });
    // Spark transfers the tree to its worker. Keep the texture data attached.
    const extra = { lodTree: tree.slice(), sh1, sh2, sh3a, sh3b };
    return { encoding, numSh, data: { numSplats, extArrays: [a, b], extra } };
  } catch {
    return undefined;
  }
}

export async function cachedKeys(prefix) {
  try {
    const db = await database();
    if (!db) return new Set();
    const store = db.transaction("data").objectStore("data");
    const request = store.getAllKeys(IDBKeyRange.bound(prefix, prefix + "\uffff"));
    return await new Promise((resolve, reject) => {
      request.onsuccess = () => resolve(new Set(request.result));
      request.onerror = reject;
    });
  } catch {
    return new Set();
  }
}
