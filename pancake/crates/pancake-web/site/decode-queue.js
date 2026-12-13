// Keep one pending original per decoder and preserve the engine's requested order.
export function stackDecodeQueue(files, decoders) {
    const slots = decoders.map(decode => ({ decode, index: -1, pending: null }));
    let closed = false;

    function start(slot, index) {
        slot.index = index;
        slot.pending = Promise.resolve().then(() => slot.decode(files[index])).catch(() => undefined);
    }

    function ahead(index) {
        const end = Math.min(files.length, index + slots.length + 1);
        for (let next = index + 1; next < end; ++next) {
            if (slots.some(slot => slot.index === next)) continue;
            const free = slots.find(slot => slot.pending === null);
            if (!free) break;
            start(free, next);
        }
    }

    return {
        async load(index) {
            if (closed || index >= files.length) return undefined;
            if (index === 0) {
                // The owning engine reads the document metadata from the first original.
                ahead(index);
                return undefined;
            }
            const slot = slots.find(slot => slot.index === index)
                ?? slots.find(slot => slot.pending === null)
                ?? slots.find(slot => slot.index < index);
            if (!slot) return undefined;
            if (slot.pending !== null && slot.index !== index) {
                // A staged anchor can bypass this decoder. Finish its old request
                // before giving the same worker another file.
                await slot.pending;
                if (closed) return undefined;
                slot.pending = null;
            }
            if (slot.pending === null) start(slot, index);
            const result = await slot.pending;
            slot.index = -1;
            slot.pending = null;
            if (closed) return undefined;
            ahead(index);
            return result;
        },
        close() {
            closed = true;
            for (const slot of slots) {
                slot.index = -1;
                slot.pending = null;
            }
        },
    };
}
