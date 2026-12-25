"use strict";
let wasm_bindgen = (function(exports) {
    let script_src;
    if (typeof document !== 'undefined' && document.currentScript !== null) {
        script_src = new URL(document.currentScript.src, location.href).toString();
    }

    /**
     * Immutable snapshot for browser-local transactional recovery.
     */
    class BrowserCheckpoint {
        static __wrap(ptr) {
            const obj = Object.create(BrowserCheckpoint.prototype);
            obj.__wbg_ptr = ptr;
            BrowserCheckpointFinalization.register(obj, obj.__wbg_ptr, obj);
            return obj;
        }
        __destroy_into_raw() {
            const ptr = this.__wbg_ptr;
            this.__wbg_ptr = 0;
            BrowserCheckpointFinalization.unregister(this);
            return ptr;
        }
        free() {
            const ptr = this.__destroy_into_raw();
            wasm.__wbg_browsercheckpoint_free(ptr, 0);
        }
        /**
         * Number of durable assets the manifest references.
         * @returns {number}
         */
        asset_count() {
            const ret = wasm.browsercheckpoint_asset_count(this.__wbg_ptr);
            return ret >>> 0;
        }
        /**
         * Project manifest small enough to publish in one database transaction.
         *
         * # Errors
         * Returns serialization or history size errors.
         * @returns {Uint8Array}
         */
        header() {
            const ret = wasm.browsercheckpoint_header(this.__wbg_ptr);
            if (ret[3]) {
                throw takeFromExternrefTable0(ret[2]);
            }
            var v1 = getArrayU8FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 1, 1);
            return v1;
        }
        /**
         * Start a cooperative recovery write that can yield to an interaction between chunks.
         * # Errors
         * Returns an invalid donor index.
         * @param {number} index
         * @returns {CheckpointStream}
         */
        stream(index) {
            const ret = wasm.browsercheckpoint_stream(this.__wbg_ptr, index);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return CheckpointStream.__wrap(ret[0]);
        }
        /**
         * Send one immutable donor to an OPFS writer in bounded chunks.
         *
         * # Errors
         * Returns a failed scratch write or unavailable image chunk.
         * @param {number} index
         * @param {Function} append
         */
        write_asset(index, append) {
            const ret = wasm.browsercheckpoint_write_asset(this.__wbg_ptr, index, append);
            if (ret[1]) {
                throw takeFromExternrefTable0(ret[0]);
            }
        }
    }
    if (Symbol.dispose) BrowserCheckpoint.prototype[Symbol.dispose] = BrowserCheckpoint.prototype.free;
    exports.BrowserCheckpoint = BrowserCheckpoint;

    /**
     * Full-precision image retained in worker memory until the workspace resets.
     */
    class BrowserImage {
        static __wrap(ptr) {
            const obj = Object.create(BrowserImage.prototype);
            obj.__wbg_ptr = ptr;
            BrowserImageFinalization.register(obj, obj.__wbg_ptr, obj);
            return obj;
        }
        __destroy_into_raw() {
            const ptr = this.__wbg_ptr;
            this.__wbg_ptr = 0;
            BrowserImageFinalization.unregister(this);
            return ptr;
        }
        free() {
            const ptr = this.__destroy_into_raw();
            wasm.__wbg_browserimage_free(ptr, 0);
        }
        /**
         * Find likely source captures without reading their files.
         * @param {number} x
         * @param {number} y
         * @param {number} count
         * @returns {Uint32Array}
         */
        brush_frames(x, y, count) {
            const ret = wasm.browserimage_brush_frames(this.__wbg_ptr, x, y, count);
            var v1 = getArrayU32FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 4, 4);
            return v1;
        }
        /**
         * Sample the depth grid at the result viewer's resolution.
         *
         * # Errors
         *
         * Returns an unavailable depth estimate or mismatched crop.
         * @param {number} width
         * @param {number} height
         * @returns {BrowserPreview}
         */
        depth_preview(width, height) {
            const ret = wasm.browserimage_depth_preview(this.__wbg_ptr, width, height);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return BrowserPreview.__wrap(ret[0]);
        }
        /**
         * Encode the selected artifact and verify the picker name against its encoder.
         *
         * # Errors
         * Returns an unsupported artifact, invalid destination or encoding error.
         * @param {string} recipe
         * @param {string} destination
         * @param {Function} progress
         * @returns {Uint8Array}
         */
        export(recipe, destination, progress) {
            let ptr0, len0, ptr1, len1;
            try {
                ptr0 = passStringToWasm0(recipe, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                len0 = WASM_VECTOR_LEN;
                ptr1 = passStringToWasm0(destination, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                len1 = WASM_VECTOR_LEN;
            } catch (e) {
                if (ptr1) { wasm.__wbindgen_free(ptr1, len1 * 1, 1); }
                if (ptr0) { wasm.__wbindgen_free(ptr0, len0 * 1, 1); }
                throw e;
            }
            const ret = wasm.browserimage_export(this.__wbg_ptr, ptr0, len0, ptr1, len1, progress);
            if (ret[3]) {
                throw takeFromExternrefTable0(ret[2]);
            }
            var v3 = getArrayU8FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 1, 1);
            return v3;
        }
        /**
         * Sample the exact artifact bound to the export sheet.
         * # Errors
         * Returns invalid encoding options, missing diagnostics, or a display allocation error.
         * @param {string} recipe
         * @returns {BrowserPreview}
         */
        export_preview(recipe) {
            const ptr0 = passStringToWasm0(recipe, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len0 = WASM_VECTOR_LEN;
            const ret = wasm.browserimage_export_preview(this.__wbg_ptr, ptr0, len0);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return BrowserPreview.__wrap(ret[0]);
        }
        /**
         * Describe the exact alignment applied to the submitted bracket.
         *
         * # Errors
         * Returns a serialization failure.
         * @returns {string}
         */
        frame_review() {
            let deferred2_0;
            let deferred2_1;
            try {
                const ret = wasm.browserimage_frame_review(this.__wbg_ptr);
                var ptr1 = ret[0];
                var len1 = ret[1];
                if (ret[3]) {
                    ptr1 = 0; len1 = 0;
                    throw takeFromExternrefTable0(ret[2]);
                }
                deferred2_0 = ptr1;
                deferred2_1 = len1;
                return getStringFromWasm0(ptr1, len1);
            } finally {
                wasm.__wbindgen_free(deferred2_0, deferred2_1, 1);
            }
        }
        /**
         * Dimensions and crop placement in the original first-frame canvas.
         * @returns {string}
         */
        geometry() {
            let deferred1_0;
            let deferred1_1;
            try {
                const ret = wasm.browserimage_geometry(this.__wbg_ptr);
                deferred1_0 = ret[0];
                deferred1_1 = ret[1];
                return getStringFromWasm0(ret[0], ret[1]);
            } finally {
                wasm.__wbindgen_free(deferred1_0, deferred1_1, 1);
            }
        }
        /**
         * Whether a compatible image encoder has a common profile to embed.
         * @returns {boolean}
         */
        has_embedded_profile() {
            const ret = wasm.browserimage_has_embedded_profile(this.__wbg_ptr);
            return ret !== 0;
        }
        /**
         * Build a display-sized PNG while retaining the original output.
         *
         * # Errors
         *
         * Returns invalid geometry, resampling or encoding errors.
         * @param {number} width
         * @param {number} height
         * @returns {Uint8Array}
         */
        preview(width, height) {
            const ret = wasm.browserimage_preview(this.__wbg_ptr, width, height);
            if (ret[3]) {
                throw takeFromExternrefTable0(ret[2]);
            }
            var v1 = getArrayU8FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 1, 1);
            return v1;
        }
        /**
         * Sample the stack for Slint without encoding and decoding a temporary PNG.
         * # Errors
         * Returns an invalid geometry or raster sampling error.
         * @param {number} width
         * @param {number} height
         * @returns {BrowserPreview}
         */
        preview_raster(width, height) {
            const ret = wasm.browserimage_preview_raster(this.__wbg_ptr, width, height);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return BrowserPreview.__wrap(ret[0]);
        }
        /**
         * Describe saved original and pixel identities for a named render.
         * # Errors
         * Returns an error if the report cannot be serialized.
         * @returns {string}
         */
        provenance() {
            let deferred2_0;
            let deferred2_1;
            try {
                const ret = wasm.browserimage_provenance(this.__wbg_ptr);
                var ptr1 = ret[0];
                var len1 = ret[1];
                if (ret[3]) {
                    ptr1 = 0; len1 = 0;
                    throw takeFromExternrefTable0(ret[2]);
                }
                deferred2_0 = ptr1;
                deferred2_1 = len1;
                return getStringFromWasm0(ptr1, len1);
            } finally {
                wasm.__wbindgen_free(deferred2_0, deferred2_1, 1);
            }
        }
        /**
         * Restore an exact result from a local backing reader.
         * # Errors
         * Returns an incomplete read, checksum failure or invalid capture labels.
         * @param {Function} source
         * @param {string[]} names
         * @returns {BrowserImage}
         */
        static read_cache(source, names) {
            const ptr0 = passArrayJsValueToWasm0(names, wasm.__wbindgen_malloc);
            const len0 = WASM_VECTOR_LEN;
            const ret = wasm.browserimage_read_cache(source, ptr0, len0);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return BrowserImage.__wrap(ret[0]);
        }
        /**
         * Enter Retouch over this immutable computed stack.
         *
         * # Errors
         * Returns invalid result bounds or image geometry.
         * @returns {BrowserRetouch}
         */
        retouch() {
            const ret = wasm.browserimage_retouch(this.__wbg_ptr);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return BrowserRetouch.__wrap(ret[0]);
        }
        /**
         * Read one retained attribution without transferring a full-resolution map.
         * @param {number} x
         * @param {number} y
         * @returns {string}
         */
        source_at(x, y) {
            let deferred1_0;
            let deferred1_1;
            try {
                const ret = wasm.browserimage_source_at(this.__wbg_ptr, x, y);
                deferred1_0 = ret[0];
                deferred1_1 = ret[1];
                return getStringFromWasm0(ret[0], ret[1]);
            } finally {
                wasm.__wbindgen_free(deferred1_0, deferred1_1, 1);
            }
        }
        /**
         * Prepare transferable color and depth for the separate animation worker.
         *
         * # Errors
         *
         * Returns an unavailable depth estimate or a raster allocation error.
         * @returns {WiggleSource}
         */
        wiggle_source() {
            const ret = wasm.browserimage_wiggle_source(this.__wbg_ptr);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return WiggleSource.__wrap(ret[0]);
        }
        /**
         * Stream a sealed result to browser-owned storage in bounded blocks.
         * # Errors
         * Returns an unavailable writer or invalid result metadata.
         * @param {Function} sink
         */
        write_cache(sink) {
            const ret = wasm.browserimage_write_cache(this.__wbg_ptr, sink);
            if (ret[1]) {
                throw takeFromExternrefTable0(ret[0]);
            }
        }
    }
    if (Symbol.dispose) BrowserImage.prototype[Symbol.dispose] = BrowserImage.prototype.free;
    exports.BrowserImage = BrowserImage;

    /**
     * One bounded display raster and the dimensions used to position it.
     */
    class BrowserPreview {
        static __wrap(ptr) {
            const obj = Object.create(BrowserPreview.prototype);
            obj.__wbg_ptr = ptr;
            BrowserPreviewFinalization.register(obj, obj.__wbg_ptr, obj);
            return obj;
        }
        __destroy_into_raw() {
            const ptr = this.__wbg_ptr;
            this.__wbg_ptr = 0;
            BrowserPreviewFinalization.unregister(this);
            return ptr;
        }
        free() {
            const ptr = this.__destroy_into_raw();
            wasm.__wbg_browserpreview_free(ptr, 0);
        }
        /**
         * Source dimensions used to place the preview in viewer coordinates.
         * @returns {Uint32Array}
         */
        dimensions() {
            const ret = wasm.browserpreview_dimensions(this.__wbg_ptr);
            var v1 = getArrayU32FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 4, 4);
            return v1;
        }
        /**
         * Physical dimensions of the transferred display pixels.
         * @returns {Uint32Array}
         */
        raster_dimensions() {
            const ret = wasm.browserpreview_raster_dimensions(this.__wbg_ptr);
            var v1 = getArrayU32FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 4, 4);
            return v1;
        }
        /**
         * Transfer the bounded preview without retaining an extra Wasm copy.
         * @returns {Uint8Array}
         */
        take_bytes() {
            const ret = wasm.browserpreview_take_bytes(this.__wbg_ptr);
            var v1 = getArrayU8FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 1, 1);
            return v1;
        }
        /**
         * Transfer the companion tile once, if the fitted request included one.
         * @returns {BrowserPreview | undefined}
         */
        take_thumbnail() {
            const ret = wasm.browserpreview_take_thumbnail(this.__wbg_ptr);
            return ret === 0 ? undefined : BrowserPreview.__wrap(ret);
        }
    }
    if (Symbol.dispose) BrowserPreview.prototype[Symbol.dispose] = BrowserPreview.prototype.free;
    exports.BrowserPreview = BrowserPreview;

    /**
     * Retouch data owned by the dedicated compute worker.
     */
    class BrowserRetouch {
        static __wrap(ptr) {
            const obj = Object.create(BrowserRetouch.prototype);
            obj.__wbg_ptr = ptr;
            BrowserRetouchFinalization.register(obj, obj.__wbg_ptr, obj);
            return obj;
        }
        __destroy_into_raw() {
            const ptr = this.__wbg_ptr;
            this.__wbg_ptr = 0;
            BrowserRetouchFinalization.unregister(this);
            return ptr;
        }
        free() {
            const ptr = this.__destroy_into_raw();
            wasm.__wbg_browserretouch_free(ptr, 0);
        }
        /**
         * Load an original with its stored registration for editing.
         *
         * # Errors
         * Returns invalid index, profile, file contents or size.
         * @param {BrowserImage} result
         * @param {BrowserStacker} runtime
         * @param {number} index
         * @param {File} file
         * @param {Function | null} [storage]
         * @returns {Promise<number>}
         */
        admit_frame(result, runtime, index, file, storage) {
            _assertClass(result, BrowserImage);
            _assertClass(runtime, BrowserStacker);
            const val1 = +index;
            const ret = wasm.browserretouch_admit_frame(this.__wbg_ptr, result.__wbg_ptr, runtime.__wbg_ptr, val1, file, isLikeNone(storage) ? 0 : addToExternrefTable0(storage));
            return ret;
        }
        /**
         * Pick the best registered original under the cursor. Return whether it changed.
         *
         * # Errors
         * Returns invalid pixels or registration.
         * @param {number} x
         * @param {number} y
         * @param {Uint32Array | number[]} frames
         * @returns {boolean}
         */
        auto_source(x, y, frames) {
            const val2 = +x;
            const val3 = +y;
            const ptr0 = passArray32ToWasm0(frames, wasm.__wbindgen_malloc);
            const len0 = WASM_VECTOR_LEN;
            const ret = wasm.browserretouch_auto_source(this.__wbg_ptr, val2, val3, ptr0, len0);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return ret[0] !== 0;
        }
        /**
         * Bounds of the editing surface in first-frame coordinates.
         * @returns {Uint32Array}
         */
        bounds() {
            const ret = wasm.browserretouch_bounds(this.__wbg_ptr);
            var v1 = getArrayU32FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 4, 4);
            return v1;
        }
        /**
         * Count the originals in a saved workfile.
         * @returns {number}
         */
        capture_count() {
            const ret = wasm.browserretouch_capture_count(this.__wbg_ptr);
            return ret >>> 0;
        }
        /**
         * Record the encoded source fingerprints and exact reference-space transforms.
         *
         * # Errors
         * Returns an invalid catalog, fingerprint, or capture transform.
         * @param {BrowserImage} result
         * @param {string} names_and_hashes
         */
        catalog(result, names_and_hashes) {
            _assertClass(result, BrowserImage);
            const ptr0 = passStringToWasm0(names_and_hashes, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len0 = WASM_VECTOR_LEN;
            const ret = wasm.browserretouch_catalog(this.__wbg_ptr, result.__wbg_ptr, ptr0, len0);
            if (ret[1]) {
                throw takeFromExternrefTable0(ret[0]);
            }
        }
        /**
         * Freeze metadata and asset references while the editor can keep painting.
         * @returns {BrowserCheckpoint}
         */
        checkpoint() {
            const ret = wasm.browserretouch_checkpoint(this.__wbg_ptr);
            return BrowserCheckpoint.__wrap(ret);
        }
        /**
         * Serialized signature for the source and registration shown in comparison.
         * @returns {string}
         */
        comparison_state() {
            let deferred1_0;
            let deferred1_1;
            try {
                const ret = wasm.browserretouch_comparison_state(this.__wbg_ptr);
                deferred1_0 = ret[0];
                deferred1_1 = ret[1];
                return getStringFromWasm0(ret[0], ret[1]);
            } finally {
                wasm.__wbindgen_free(deferred1_0, deferred1_1, 1);
            }
        }
        /**
         * Preview the exact committed artifact chosen by the delivery sheet.
         *
         * # Errors
         * Returns a stale edit, unsupported artifact, or failed render.
         * @param {string} recipe
         * @param {number} revision
         * @returns {BrowserPreview}
         */
        delivery_preview(recipe, revision) {
            const val2 = +revision;
            const ptr0 = passStringToWasm0(recipe, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len0 = WASM_VECTOR_LEN;
            const ret = wasm.browserretouch_delivery_preview(this.__wbg_ptr, ptr0, len0, val2);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return BrowserPreview.__wrap(ret[0]);
        }
        /**
         * Whether this workfile has unsaved layer changes.
         * @returns {boolean}
         */
        dirty() {
            const ret = wasm.browserretouch_dirty(this.__wbg_ptr);
            return ret !== 0;
        }
        /**
         * Encode the exact current revision or selection in the chosen format.
         *
         * # Errors
         * Returns unavailable masks, invalid names or encoding failures.
         * @param {string} recipe
         * @param {string} destination
         * @param {Function} progress
         * @returns {Promise<Uint8Array>}
         */
        export(recipe, destination, progress) {
            let ptr0, len0, ptr1, len1;
            try {
                ptr0 = passStringToWasm0(recipe, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                len0 = WASM_VECTOR_LEN;
                ptr1 = passStringToWasm0(destination, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                len1 = WASM_VECTOR_LEN;
            } catch (e) {
                if (ptr1) { wasm.__wbindgen_free(ptr1, len1 * 1, 1); }
                if (ptr0) { wasm.__wbindgen_free(ptr0, len0 * 1, 1); }
                throw e;
            }
            const ret = wasm.browserretouch_export(this.__wbg_ptr, ptr0, len0, ptr1, len1, progress);
            return ret;
        }
        /**
         * Import a grayscale selection mask at its validated first-frame placement.
         *
         * # Errors
         * Returns a storage, dimensions, format, or placement error.
         * @param {File} file
         * @returns {Promise<void>}
         */
        import_mask(file) {
            const ret = wasm.browserretouch_import_mask(this.__wbg_ptr, file);
            return ret;
        }
        /**
         * Apply a serialized command from the shared workspace.
         *
         * # Errors
         * Returns invalid event data or an unavailable operation.
         * @param {string} json
         * @returns {boolean}
         */
        input(json) {
            const ptr0 = passStringToWasm0(json, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len0 = WASM_VECTOR_LEN;
            const ret = wasm.browserretouch_input(this.__wbg_ptr, ptr0, len0);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return ret[0] !== 0;
        }
        /**
         * Resolve already-recorded bytes before reading a capture from local storage.
         * @param {number} index
         * @returns {Uint8Array}
         */
        known_fingerprint(index) {
            const ret = wasm.browserretouch_known_fingerprint(this.__wbg_ptr, index);
            var v1 = getArrayU8FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 1, 1);
            return v1;
        }
        /**
         * Read the cache key embedded as a hint in a normal editable project.
         * # Errors
         * Returns invalid project metadata or an unsafe cache key.
         * @param {Function} source
         * @returns {string | undefined}
         */
        static linked_cache_hint(source) {
            const ret = wasm.browserretouch_linked_cache_hint(source);
            if (ret[3]) {
                throw takeFromExternrefTable0(ret[2]);
            }
            let v1;
            if (ret[0] !== 0) {
                v1 = getStringFromWasm0(ret[0], ret[1]);
                wasm.__wbindgen_free(ret[0], ret[1] * 1, 1);
            }
            return v1;
        }
        /**
         * Store a self-contained local copy that can reopen without file grants.
         * # Errors
         * Returns an oversized or invalid workfile.
         * @returns {Uint8Array}
         */
        local_copy() {
            const ret = wasm.browserretouch_local_copy(this.__wbg_ptr);
            if (ret[3]) {
                throw takeFromExternrefTable0(ret[2]);
            }
            var v1 = getArrayU8FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 1, 1);
            return v1;
        }
        /**
         * Load a durable Pancake project from a user-selected handle.
         *
         * # Errors
         * Rejects an oversized, invalid, inaccessible or unsupported workfile.
         * @param {File} file
         * @returns {Promise<BrowserRetouch>}
         */
        static open(file) {
            const ret = wasm.browserretouch_open(file);
            return ret;
        }
        /**
         * Open a project in bounded reads and page large donors from its immutable File.
         * # Errors
         * Returns invalid project bytes or an unavailable file reader.
         * @param {Function} source
         * @param {Function} page
         * @returns {BrowserRetouch}
         */
        static open_backed(source, page) {
            const ret = wasm.browserretouch_open_backed(source, page);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return BrowserRetouch.__wrap(ret[0]);
        }
        /**
         * Rebuild a linked project from user-granted original files and saved registration.
         * # Errors
         * Returns a missing original, changed capture, failed reconstruction or invalid edit graph.
         * @param {BrowserStacker} stacker
         * @param {Function} source
         * @param {Array<any>} files
         * @param {BrowserImage | null} [cached]
         * @returns {Promise<BrowserRetouch>}
         */
        static open_linked(stacker, source, files, cached) {
            _assertClass(stacker, BrowserStacker);
            let ptr0 = 0;
            if (!isLikeNone(cached)) {
                _assertClass(cached, BrowserImage);
                ptr0 = cached.__destroy_into_raw();
            }
            const ret = wasm.browserretouch_open_linked(stacker.__wbg_ptr, source, files, ptr0);
            return ret;
        }
        /**
         * Pin an original already admitted by the browser's source loader.
         *
         * # Errors
         * Returns an unavailable donor.
         * @param {number} donor
         */
        pin(donor) {
            const ret = wasm.browserretouch_pin(this.__wbg_ptr, donor);
            if (ret[1]) {
                throw takeFromExternrefTable0(ret[0]);
            }
        }
        /**
         * Use a second result after the owner verifies the same file identities.
         *
         * # Errors
         * Returns incompatible alignment or unavailable donor storage.
         * @param {BrowserImage} base
         * @param {BrowserImage} other
         */
        pin_alternate(base, other) {
            _assertClass(base, BrowserImage);
            _assertClass(other, BrowserImage);
            const ret = wasm.browserretouch_pin_alternate(this.__wbg_ptr, base.__wbg_ptr, other.__wbg_ptr);
            if (ret[1]) {
                throw takeFromExternrefTable0(ret[0]);
            }
        }
        /**
         * Keep an original selected for sequential frame browsing.
         * # Errors
         * Rejects an unavailable donor.
         * @param {number} donor
         * @param {number} index
         */
        pin_original(donor, index) {
            const ret = wasm.browserretouch_pin_original(this.__wbg_ptr, donor, index);
            if (ret[1]) {
                throw takeFromExternrefTable0(ret[0]);
            }
        }
        /**
         * Place a retained stack on a reopened editor's verified capture geometry.
         * # Errors
         * Returns an incompatible stack or missing original identity.
         * @param {BrowserImage} other
         */
        pin_workfile_alternate(other) {
            _assertClass(other, BrowserImage);
            const ret = wasm.browserretouch_pin_workfile_alternate(this.__wbg_ptr, other.__wbg_ptr);
            if (ret[1]) {
                throw takeFromExternrefTable0(ret[0]);
            }
        }
        /**
         * Produce the viewport-size byte raster consumed by Slint.
         *
         * # Errors
         * Returns invalid or unavailable display pixels.
         * @param {number} width
         * @param {number} height
         * @param {Uint32Array | number[]} detail
         * @param {string} view
         * @returns {BrowserPreview}
         */
        preview(width, height, detail, view) {
            const val3 = +width;
            const val4 = +height;
            let ptr0, len0, ptr1, len1;
            try {
                ptr0 = passArray32ToWasm0(detail, wasm.__wbindgen_malloc);
                len0 = WASM_VECTOR_LEN;
                ptr1 = passStringToWasm0(view, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                len1 = WASM_VECTOR_LEN;
            } catch (e) {
                if (ptr1) { wasm.__wbindgen_free(ptr1, len1 * 1, 1); }
                if (ptr0) { wasm.__wbindgen_free(ptr0, len0 * 4, 4); }
                throw e;
            }
            const ret = wasm.browserretouch_preview(this.__wbg_ptr, val3, val4, ptr0, len0, ptr1, len1);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return BrowserPreview.__wrap(ret[0]);
        }
        /**
         * Open a completed local recovery manifest and its immutable image chunks.
         *
         * # Errors
         * Returns failure if a manifest, chunk, or checksum is unavailable.
         * @param {Uint8Array | number[]} header
         * @param {Array<any>} readers
         * @returns {BrowserRetouch}
         */
        static recover(header, readers) {
            const ptr0 = passArray8ToWasm0(header, wasm.__wbindgen_malloc);
            const len0 = WASM_VECTOR_LEN;
            const ret = wasm.browserretouch_recover(ptr0, len0, readers);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return BrowserRetouch.__wrap(ret[0]);
        }
        /**
         * Check a relocated original and apply the recorded normalization to its immutable pixels.
         *
         * # Errors
         * Returns a missing original, mismatched content, or decoding or storage failure.
         * @param {BrowserStacker} runtime
         * @param {number} index
         * @param {File} file
         * @param {Function | null} [storage]
         * @returns {Promise<void>}
         */
        relink(runtime, index, file, storage) {
            _assertClass(runtime, BrowserStacker);
            const val1 = +index;
            const ret = wasm.browserretouch_relink(this.__wbg_ptr, runtime.__wbg_ptr, val1, file, isLikeNone(storage) ? 0 : addToExternrefTable0(storage));
            return ret;
        }
        /**
         * Match a file selected alongside a batch of other originals.
         * # Errors
         * Returns unavailable data or a verified match that fails to decode.
         * @param {BrowserStacker} runtime
         * @param {File} file
         * @param {Function | null} [storage]
         * @returns {Promise<boolean>}
         */
        relink_matching(runtime, file, storage) {
            _assertClass(runtime, BrowserStacker);
            const ret = wasm.browserretouch_relink_matching(this.__wbg_ptr, runtime.__wbg_ptr, file, isLikeNone(storage) ? 0 : addToExternrefTable0(storage));
            return ret;
        }
        /**
         * Publish a batch relink summary from the current capture catalog.
         * # Errors
         * Returns a message when the selected files linked none of the missing originals.
         * @param {number} linked
         */
        report_relinked(linked) {
            const ret = wasm.browserretouch_report_relinked(this.__wbg_ptr, linked);
            if (ret[1]) {
                throw takeFromExternrefTable0(ret[0]);
            }
        }
        /**
         * Revision to associate with persistence and export responses.
         * @returns {number}
         */
        revision() {
            const ret = wasm.browserretouch_revision(this.__wbg_ptr);
            return ret >>> 0;
        }
        /**
         * Identify the exported history head and all durable branch metadata.
         * @returns {Uint32Array}
         */
        save_point() {
            const ret = wasm.browserretouch_save_point(this.__wbg_ptr);
            var v1 = getArrayU32FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 4, 4);
            return v1;
        }
        /**
         * Acknowledge publication of a previously requested history state.
         *
         * # Errors
         * Returns an invalid save token.
         * @param {Uint32Array | number[]} point
         */
        saved(point) {
            const ptr0 = passArray32ToWasm0(point, wasm.__wbindgen_malloc);
            const len0 = WASM_VECTOR_LEN;
            const ret = wasm.browserretouch_saved(this.__wbg_ptr, ptr0, len0);
            if (ret[1]) {
                throw takeFromExternrefTable0(ret[0]);
            }
        }
        /**
         * Open the exact region identified by the stack's quality report.
         * # Errors
         * Returns invalid geometry or a full selection history.
         * @param {Uint32Array | number[]} coordinates
         */
        select_quality_region(coordinates) {
            const ptr0 = passArray32ToWasm0(coordinates, wasm.__wbindgen_malloc);
            const len0 = WASM_VECTOR_LEN;
            const ret = wasm.browserretouch_select_quality_region(this.__wbg_ptr, ptr0, len0);
            if (ret[1]) {
                throw takeFromExternrefTable0(ret[0]);
            }
        }
        /**
         * Label the originals in their retained order before decoding donors.
         *
         * # Errors
         * Returns malformed capture labels.
         * @param {string} labels
         */
        set_capture_labels(labels) {
            const ptr0 = passStringToWasm0(labels, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len0 = WASM_VECTOR_LEN;
            const ret = wasm.browserretouch_set_capture_labels(this.__wbg_ptr, ptr0, len0);
            if (ret[1]) {
                throw takeFromExternrefTable0(ret[0]);
            }
        }
        /**
         * Attach a frozen ordered bracket to the editable workfile.
         * # Errors
         * Returns invalid stack-project metadata.
         * @param {string} serialized
         */
        set_stack_project(serialized) {
            const ptr0 = passStringToWasm0(serialized, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len0 = WASM_VECTOR_LEN;
            const ret = wasm.browserretouch_set_stack_project(this.__wbg_ptr, ptr0, len0);
            if (ret[1]) {
                throw takeFromExternrefTable0(ret[0]);
            }
        }
        /**
         * Workfile recipe needed to reopen its owning tab.
         * # Errors
         * Returns an invalid or oversized project.
         * @returns {string | undefined}
         */
        stack_project() {
            const ret = wasm.browserretouch_stack_project(this.__wbg_ptr);
            if (ret[3]) {
                throw takeFromExternrefTable0(ret[2]);
            }
            let v1;
            if (ret[0] !== 0) {
                v1 = getStringFromWasm0(ret[0], ret[1]);
                wasm.__wbindgen_free(ret[0], ret[1] * 1, 1);
            }
            return v1;
        }
        /**
         * State of the controls projected by the shared Slint presenter.
         * @returns {string}
         */
        state() {
            let deferred1_0;
            let deferred1_1;
            try {
                const ret = wasm.browserretouch_state(this.__wbg_ptr);
                deferred1_0 = ret[0];
                deferred1_1 = ret[1];
                return getStringFromWasm0(ret[0], ret[1]);
            } finally {
                wasm.__wbindgen_free(deferred1_0, deferred1_1, 1);
            }
        }
    }
    if (Symbol.dispose) BrowserRetouch.prototype[Symbol.dispose] = BrowserRetouch.prototype.free;
    exports.BrowserRetouch = BrowserRetouch;

    /**
     * Display-only color and depth owned by the animation worker.
     */
    class BrowserScene {
        static __wrap(ptr) {
            const obj = Object.create(BrowserScene.prototype);
            obj.__wbg_ptr = ptr;
            BrowserSceneFinalization.register(obj, obj.__wbg_ptr, obj);
            return obj;
        }
        __destroy_into_raw() {
            const ptr = this.__wbg_ptr;
            this.__wbg_ptr = 0;
            BrowserSceneFinalization.unregister(this);
            return ptr;
        }
        free() {
            const ptr = this.__destroy_into_raw();
            wasm.__wbg_browserscene_free(ptr, 0);
        }
        /**
         * Width and height for the transferred display pixels.
         * @returns {Uint32Array}
         */
        dimensions() {
            const ret = wasm.browserscene_dimensions(this.__wbg_ptr);
            var v1 = getArrayU32FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 4, 4);
            return v1;
        }
        /**
         * Rebuild the shared scene after a transfer from the stack worker.
         * # Errors
         * Returns invalid color shape, depth samples or crop geometry.
         * @param {string} geometry
         * @param {Uint8Array | number[]} colors
         * @param {Float32Array | number[]} samples
         * @returns {BrowserScene}
         */
        static from_transfer(geometry, colors, samples) {
            let ptr0, len0, ptr1, len1, ptr2, len2;
            try {
                ptr0 = passStringToWasm0(geometry, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                len0 = WASM_VECTOR_LEN;
                ptr1 = passArray8ToWasm0(colors, wasm.__wbindgen_malloc);
                len1 = WASM_VECTOR_LEN;
                ptr2 = passArrayF32ToWasm0(samples, wasm.__wbindgen_malloc);
                len2 = WASM_VECTOR_LEN;
            } catch (e) {
                if (ptr2) { wasm.__wbindgen_free(ptr2, len2 * 4, 4); }
                if (ptr1) { wasm.__wbindgen_free(ptr1, len1 * 1, 1); }
                if (ptr0) { wasm.__wbindgen_free(ptr0, len0 * 1, 1); }
                throw e;
            }
            const ret = wasm.browserscene_from_transfer(ptr0, len0, ptr1, len1, ptr2, len2);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return BrowserScene.__wrap(ret[0]);
        }
        /**
         * Transfer a full-size circular view in display RGBA.
         *
         * # Errors
         *
         * Returns invalid parameters or a native raster allocation error.
         * @param {number} turn
         * @param {number} magnitude
         * @param {number} pivot
         * @returns {Uint8Array}
         */
        wiggle(turn, magnitude, pivot) {
            const ret = wasm.browserscene_wiggle(this.__wbg_ptr, turn, magnitude, pivot);
            if (ret[3]) {
                throw takeFromExternrefTable0(ret[2]);
            }
            var v1 = getArrayU8FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 1, 1);
            return v1;
        }
    }
    if (Symbol.dispose) BrowserScene.prototype[Symbol.dispose] = BrowserScene.prototype.free;
    exports.BrowserScene = BrowserScene;

    /**
     * One qualified device owned by a dedicated browser worker.
     */
    class BrowserStacker {
        static __wrap(ptr) {
            const obj = Object.create(BrowserStacker.prototype);
            obj.__wbg_ptr = ptr;
            BrowserStackerFinalization.register(obj, obj.__wbg_ptr, obj);
            return obj;
        }
        __destroy_into_raw() {
            const ptr = this.__wbg_ptr;
            this.__wbg_ptr = 0;
            BrowserStackerFinalization.unregister(this);
            return ptr;
        }
        free() {
            const ptr = this.__destroy_into_raw();
            wasm.__wbg_browserstacker_free(ptr, 0);
        }
        /**
         * Check a capture before handing the bracket to the numerical worker.
         *
         * An unreadable or unsupported metadata header is deferred to the real
         * decoder. The working budget never depends on a guessed resolution.
         * # Errors
         * Returns invalid stack settings or an unaddressable bracket count.
         * @param {File} file
         * @param {string} settings_json
         * @param {number} count
         * @param {boolean} first
         * @returns {Promise<string | undefined>}
         */
        capacity_error(file, settings_json, count, first) {
            const val2 = +count;
            const val3 = +first;
            const ptr0 = passStringToWasm0(settings_json, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
            const len0 = WASM_VECTOR_LEN;
            const ret = wasm.browserstacker_capacity_error(this.__wbg_ptr, file, ptr0, len0, val2, val3);
            return ret;
        }
        /**
         * Widest supported single buffer in bytes.
         * @returns {number}
         */
        get max_buffer_bytes() {
            const ret = wasm.browserstacker_max_buffer_bytes(this.__wbg_ptr);
            return ret;
        }
        /**
         * Acquire and qualify a WebGPU device.
         *
         * # Errors
         * Rejects when WebGPU or the production kernel probe is unavailable.
         * @returns {Promise<BrowserStacker>}
         */
        static open() {
            const ret = wasm.browserstacker_open();
            return ret;
        }
        /**
         * Start a stack and return its cancellation ticket before awaiting files.
         *
         * # Errors
         * Rejects invalid file handles or settings.
         * @param {Array<any>} files
         * @param {string} settings_json
         * @param {Function} on_progress
         * @param {Function | null} [on_preview]
         * @param {boolean | null} [observe_state]
         * @param {string | null} [replay_json]
         * @param {Function | null} [prefetch]
         * @returns {StackTask}
         */
        start(files, settings_json, on_progress, on_preview, observe_state, replay_json, prefetch) {
            let ptr0, len0, ptr1, len1;
            try {
                ptr0 = passStringToWasm0(settings_json, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                len0 = WASM_VECTOR_LEN;
                ptr1 = isLikeNone(replay_json) ? 0 : passStringToWasm0(replay_json, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                len1 = WASM_VECTOR_LEN;
            } catch (e) {
                if (ptr1) { wasm.__wbindgen_free(ptr1, len1 * 1, 1); }
                if (ptr0) { wasm.__wbindgen_free(ptr0, len0 * 1, 1); }
                throw e;
            }
            const ret = wasm.browserstacker_start(this.__wbg_ptr, files, ptr0, len0, on_progress, isLikeNone(on_preview) ? 0 : addToExternrefTable0(on_preview), isLikeNone(observe_state) ? 0xFFFFFF : observe_state ? 1 : 0, ptr1, len1, isLikeNone(prefetch) ? 0 : addToExternrefTable0(prefetch));
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return StackTask.__wrap(ret[0]);
        }
    }
    if (Symbol.dispose) BrowserStacker.prototype[Symbol.dispose] = BrowserStacker.prototype.free;
    exports.BrowserStacker = BrowserStacker;

    /**
     * Sequential worker-side encoder with an incremental asset checksum.
     */
    class CheckpointStream {
        static __wrap(ptr) {
            const obj = Object.create(CheckpointStream.prototype);
            obj.__wbg_ptr = ptr;
            CheckpointStreamFinalization.register(obj, obj.__wbg_ptr, obj);
            return obj;
        }
        __destroy_into_raw() {
            const ptr = this.__wbg_ptr;
            this.__wbg_ptr = 0;
            CheckpointStreamFinalization.unregister(this);
            return ptr;
        }
        free() {
            const ptr = this.__destroy_into_raw();
            wasm.__wbg_checkpointstream_free(ptr, 0);
        }
        /**
         * Encode the next bounded range, or return zero bytes after its checksum.
         * # Errors
         * Returns a failed donor read.
         * @returns {Uint8Array}
         */
        next_chunk() {
            const ret = wasm.checkpointstream_next_chunk(this.__wbg_ptr);
            if (ret[3]) {
                throw takeFromExternrefTable0(ret[2]);
            }
            var v1 = getArrayU8FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 1, 1);
            return v1;
        }
    }
    if (Symbol.dispose) CheckpointStream.prototype[Symbol.dispose] = CheckpointStream.prototype.free;
    exports.CheckpointStream = CheckpointStream;

    /**
     * The result promise and controls for one active stack.
     */
    class StackTask {
        static __wrap(ptr) {
            const obj = Object.create(StackTask.prototype);
            obj.__wbg_ptr = ptr;
            StackTaskFinalization.register(obj, obj.__wbg_ptr, obj);
            return obj;
        }
        __destroy_into_raw() {
            const ptr = this.__wbg_ptr;
            this.__wbg_ptr = 0;
            StackTaskFinalization.unregister(this);
            return ptr;
        }
        free() {
            const ptr = this.__destroy_into_raw();
            wasm.__wbg_stacktask_free(ptr, 0);
        }
        /**
         * Request cancellation of an active job.
         *
         * # Errors
         * Returns a lifecycle lock error.
         * @returns {boolean}
         */
        cancel() {
            const ret = wasm.stacktask_cancel(this.__wbg_ptr);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return ret[0] !== 0;
        }
        /**
         * Get the promise for the completed image.
         * @returns {Promise<any>}
         */
        get done() {
            const ret = wasm.stacktask_done(this.__wbg_ptr);
            return ret;
        }
        /**
         * Request a pause. Its acknowledgement arrives on the job event channel.
         *
         * # Errors
         *
         * Returns a lifecycle lock error.
         * @returns {boolean}
         */
        pause() {
            const ret = wasm.stacktask_pause(this.__wbg_ptr);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return ret[0] !== 0;
        }
        /**
         * Resume a job that has reached the pause boundary.
         *
         * # Errors
         *
         * Returns a lifecycle lock error.
         * @returns {boolean}
         */
        resume() {
            const ret = wasm.stacktask_resume(this.__wbg_ptr);
            if (ret[2]) {
                throw takeFromExternrefTable0(ret[1]);
            }
            return ret[0] !== 0;
        }
    }
    if (Symbol.dispose) StackTask.prototype[Symbol.dispose] = StackTask.prototype.free;
    exports.StackTask = StackTask;

    /**
     * Send one result representation from the stack worker to the animation worker.
     */
    class WiggleSource {
        static __wrap(ptr) {
            const obj = Object.create(WiggleSource.prototype);
            obj.__wbg_ptr = ptr;
            WiggleSourceFinalization.register(obj, obj.__wbg_ptr, obj);
            return obj;
        }
        __destroy_into_raw() {
            const ptr = this.__wbg_ptr;
            this.__wbg_ptr = 0;
            WiggleSourceFinalization.unregister(this);
            return ptr;
        }
        free() {
            const ptr = this.__destroy_into_raw();
            wasm.__wbg_wigglesource_free(ptr, 0);
        }
        /**
         * Describe the retained crop and depth map.
         * @returns {string}
         */
        geometry() {
            let deferred1_0;
            let deferred1_1;
            try {
                const ret = wasm.wigglesource_geometry(this.__wbg_ptr);
                deferred1_0 = ret[0];
                deferred1_1 = ret[1];
                return getStringFromWasm0(ret[0], ret[1]);
            } finally {
                wasm.__wbindgen_free(deferred1_0, deferred1_1, 1);
            }
        }
        /**
         * Release the color bytes for transfer.
         * @returns {Uint8Array}
         */
        take_colors() {
            const ret = wasm.wigglesource_take_colors(this.__wbg_ptr);
            var v1 = getArrayU8FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 1, 1);
            return v1;
        }
        /**
         * Release the compact depth samples for transfer.
         * @returns {Float32Array}
         */
        take_samples() {
            const ret = wasm.wigglesource_take_samples(this.__wbg_ptr);
            var v1 = getArrayF32FromWasm0(ret[0], ret[1]).slice();
            wasm.__wbindgen_free(ret[0], ret[1] * 4, 4);
            return v1;
        }
    }
    if (Symbol.dispose) WiggleSource.prototype[Symbol.dispose] = WiggleSource.prototype.free;
    exports.WiggleSource = WiggleSource;

    /**
     * Read the bundled application's version without attaching a compute device.
     * @returns {string}
     */
    function app_version() {
        let deferred1_0;
        let deferred1_1;
        try {
            const ret = wasm.app_version();
            deferred1_0 = ret[0];
            deferred1_1 = ret[1];
            return getStringFromWasm0(ret[0], ret[1]);
        } finally {
            wasm.__wbindgen_free(deferred1_0, deferred1_1, 1);
        }
    }
    exports.app_version = app_version;

    /**
     * Prepare a bounded subsequent JPEG for transfer from a decode worker.
     * # Errors
     * Rejects an unreadable original or a failed JPEG decode.
     * @param {File} file
     * @returns {Promise<any>}
     */
    function decode_stack_camera(file) {
        const ret = wasm.decode_stack_camera(file);
        return ret;
    }
    exports.decode_stack_camera = decode_stack_camera;

    /**
     * Decode one source and return a bounded display preview.
     *
     * True requests a tile, false requests a viewer raster, and an omitted
     * thumbnail flag requests both from the same decode.
     *
     * # Errors
     * Returns file read, decoding or preview errors.
     * @param {File} file
     * @param {boolean | null | undefined} thumbnail
     * @param {number} width
     * @param {number} height
     * @param {boolean | null} [rgba]
     * @param {boolean | null} [inspect]
     * @param {Uint32Array | number[] | null} [region]
     * @returns {Promise<BrowserPreview>}
     */
    function preview_file(file, thumbnail, width, height, rgba, inspect, region) {
        const val2 = +width;
        const val3 = +height;
        var ptr0 = isLikeNone(region) ? 0 : passArray32ToWasm0(region, wasm.__wbindgen_malloc);
        var len0 = WASM_VECTOR_LEN;
        const ret = wasm.preview_file(file, isLikeNone(thumbnail) ? 0xFFFFFF : thumbnail ? 1 : 0, val2, val3, isLikeNone(rgba) ? 0xFFFFFF : rgba ? 1 : 0, isLikeNone(inspect) ? 0xFFFFFF : inspect ? 1 : 0, ptr0, len0);
        return ret;
    }
    exports.preview_file = preview_file;

    /**
     * Map imported relative paths to the native workspace's capture order.
     * # Errors
     * Rejects a missing source path or an unrepresentable index.
     * @param {Array<any>} paths
     * @returns {Uint32Array}
     */
    function source_order(paths) {
        const ret = wasm.source_order(paths);
        if (ret[3]) {
            throw takeFromExternrefTable0(ret[2]);
        }
        var v1 = getArrayU32FromWasm0(ret[0], ret[1]).slice();
        wasm.__wbindgen_free(ret[0], ret[1] * 4, 4);
        return v1;
    }
    exports.source_order = source_order;
    function __wbg_get_imports() {
        const import0 = {
            __proto__: null,
            __wbg_Error_208446807d0d1e30: function(arg0, arg1) {
                const ret = Error(getStringFromWasm0(arg0, arg1));
                return ret;
            },
            __wbg_Window_41838cbcc08822b5: function(arg0) {
                const ret = arg0.Window;
                return ret;
            },
            __wbg_WorkerGlobalScope_448e3830f27a30fd: function(arg0) {
                const ret = arg0.WorkerGlobalScope;
                return ret;
            },
            __wbg___wbindgen_boolean_get_4f1baf9a00be3c74: function(arg0) {
                const v = arg0;
                const ret = typeof(v) === 'boolean' ? v : undefined;
                return isLikeNone(ret) ? 0xFFFFFF : ret ? 1 : 0;
            },
            __wbg___wbindgen_debug_string_f249a2a76caa9a55: function(arg0, arg1) {
                const ret = debugString(arg1);
                const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                const len1 = WASM_VECTOR_LEN;
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 1, len1, true);
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 0, ptr1, true);
            },
            __wbg___wbindgen_is_function_741ff2bb612836f5: function(arg0) {
                const ret = typeof(arg0) === 'function';
                return ret;
            },
            __wbg___wbindgen_is_null_c22311b1cc228e3a: function(arg0) {
                const ret = arg0 === null;
                return ret;
            },
            __wbg___wbindgen_is_string_fc456fee5d3317de: function(arg0) {
                const ret = typeof(arg0) === 'string';
                return ret;
            },
            __wbg___wbindgen_is_undefined_be5b34249ff1fc15: function(arg0) {
                const ret = arg0 === undefined;
                return ret;
            },
            __wbg___wbindgen_string_get_7ce8eee7fd327545: function(arg0, arg1) {
                const obj = arg1;
                const ret = typeof(obj) === 'string' ? obj : undefined;
                var ptr1 = isLikeNone(ret) ? 0 : passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                var len1 = WASM_VECTOR_LEN;
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 1, len1, true);
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 0, ptr1, true);
            },
            __wbg___wbindgen_throw_4c88d8bf264fd984: function(arg0, arg1) {
                throw new Error(getStringFromWasm0(arg0, arg1));
            },
            __wbg__wbg_cb_unref_09736879a3f67559: function(arg0) {
                arg0._wbg_cb_unref();
            },
            __wbg_adapterInfo_d326ebb2ef121ada: function(arg0) {
                const ret = arg0.adapterInfo;
                return ret;
            },
            __wbg_arrayBuffer_5abbcb61bd48f427: function(arg0) {
                const ret = arg0.arrayBuffer();
                return ret;
            },
            __wbg_beginComputePass_b3bb1a69e6a70bde: function(arg0, arg1) {
                const ret = arg0.beginComputePass(arg1);
                return ret;
            },
            __wbg_browserimage_new: function(arg0) {
                const ret = BrowserImage.__wrap(arg0);
                return ret;
            },
            __wbg_browserpreview_new: function(arg0) {
                const ret = BrowserPreview.__wrap(arg0);
                return ret;
            },
            __wbg_browserretouch_new: function(arg0) {
                const ret = BrowserRetouch.__wrap(arg0);
                return ret;
            },
            __wbg_browserstacker_new: function(arg0) {
                const ret = BrowserStacker.__wrap(arg0);
                return ret;
            },
            __wbg_call_275b78b3b6520b92: function() { return handleError(function (arg0, arg1, arg2, arg3, arg4) {
                const ret = arg0.call(arg1, arg2, arg3, arg4);
                return ret;
            }, arguments); },
            __wbg_call_40b008ba32f73991: function() { return handleError(function (arg0, arg1) {
                const ret = arg0.call(arg1);
                return ret;
            }, arguments); },
            __wbg_call_a410eb4b59ed5965: function() { return handleError(function (arg0, arg1, arg2) {
                const ret = arg0.call(arg1, arg2);
                return ret;
            }, arguments); },
            __wbg_call_fc92fee6137d452d: function() { return handleError(function (arg0, arg1, arg2, arg3) {
                const ret = arg0.call(arg1, arg2, arg3);
                return ret;
            }, arguments); },
            __wbg_configure_2f4cbe7746e5aa81: function() { return handleError(function (arg0, arg1) {
                arg0.configure(arg1);
            }, arguments); },
            __wbg_copyBufferToBuffer_2c8a5726f948b97e: function() { return handleError(function (arg0, arg1, arg2, arg3, arg4, arg5) {
                arg0.copyBufferToBuffer(arg1, arg2, arg3, arg4, arg5);
            }, arguments); },
            __wbg_copyBufferToBuffer_d8141ff7d5df2685: function() { return handleError(function (arg0, arg1, arg2, arg3, arg4) {
                arg0.copyBufferToBuffer(arg1, arg2, arg3, arg4);
            }, arguments); },
            __wbg_createBindGroupLayout_03a20e72b41b406e: function() { return handleError(function (arg0, arg1) {
                const ret = arg0.createBindGroupLayout(arg1);
                return ret;
            }, arguments); },
            __wbg_createBindGroup_ec4dc4d9e46e1104: function(arg0, arg1) {
                const ret = arg0.createBindGroup(arg1);
                return ret;
            },
            __wbg_createBuffer_baa81dab839b6c5c: function() { return handleError(function (arg0, arg1) {
                const ret = arg0.createBuffer(arg1);
                return ret;
            }, arguments); },
            __wbg_createCommandEncoder_a5136f45baaba888: function(arg0, arg1) {
                const ret = arg0.createCommandEncoder(arg1);
                return ret;
            },
            __wbg_createComputePipeline_6a05383609fddac6: function(arg0, arg1) {
                const ret = arg0.createComputePipeline(arg1);
                return ret;
            },
            __wbg_createPipelineLayout_a955ff1e35a63634: function(arg0, arg1) {
                const ret = arg0.createPipelineLayout(arg1);
                return ret;
            },
            __wbg_createQuerySet_b68dbafb01930a3a: function() { return handleError(function (arg0, arg1) {
                const ret = arg0.createQuerySet(arg1);
                return ret;
            }, arguments); },
            __wbg_createShaderModule_f540847678b68e08: function(arg0, arg1) {
                const ret = arg0.createShaderModule(arg1);
                return ret;
            },
            __wbg_crypto_642a55676274a4e1: function() { return handleError(function (arg0) {
                const ret = arg0.crypto;
                return ret;
            }, arguments); },
            __wbg_description_359d32310adf317e: function(arg0, arg1) {
                const ret = arg1.description;
                const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                const len1 = WASM_VECTOR_LEN;
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 1, len1, true);
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 0, ptr1, true);
            },
            __wbg_digest_7dae95a89a710980: function() { return handleError(function (arg0, arg1, arg2, arg3) {
                const ret = arg0.digest(getStringFromWasm0(arg1, arg2), arg3);
                return ret;
            }, arguments); },
            __wbg_dispatchWorkgroupsIndirect_30ab1138724a2c32: function(arg0, arg1, arg2) {
                arg0.dispatchWorkgroupsIndirect(arg1, arg2);
            },
            __wbg_dispatchWorkgroups_74a6ec8812ef9f3b: function(arg0, arg1, arg2, arg3) {
                arg0.dispatchWorkgroups(arg1 >>> 0, arg2 >>> 0, arg3 >>> 0);
            },
            __wbg_end_23ba48463344fbc0: function(arg0) {
                arg0.end();
            },
            __wbg_error_2fa67a9496f77475: function(arg0) {
                const ret = arg0.error;
                return ret;
            },
            __wbg_features_b650c8412d082ef1: function(arg0) {
                const ret = arg0.features;
                return ret;
            },
            __wbg_finish_49529a046631ad9a: function(arg0) {
                const ret = arg0.finish();
                return ret;
            },
            __wbg_finish_678df663961386ff: function(arg0, arg1) {
                const ret = arg0.finish(arg1);
                return ret;
            },
            __wbg_getBindGroupLayout_eef82f7f1e8b2d6a: function(arg0, arg1) {
                const ret = arg0.getBindGroupLayout(arg1 >>> 0);
                return ret;
            },
            __wbg_getContext_1938edb9a972f63d: function() { return handleError(function (arg0, arg1, arg2) {
                const ret = arg0.getContext(getStringFromWasm0(arg1, arg2));
                return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
            }, arguments); },
            __wbg_getMappedRange_fd3092e276caa831: function() { return handleError(function (arg0, arg1, arg2) {
                const ret = arg0.getMappedRange(arg1, arg2);
                return ret;
            }, arguments); },
            __wbg_get_2080c49015e35254: function() { return handleError(function (arg0, arg1) {
                const ret = Reflect.get(arg0, arg1);
                return ret;
            }, arguments); },
            __wbg_get_d7176cfb76d71114: function(arg0, arg1) {
                const ret = arg0[arg1 >>> 0];
                return ret;
            },
            __wbg_get_unchecked_e6325ad374eff861: function(arg0, arg1) {
                const ret = arg0[arg1 >>> 0];
                return ret;
            },
            __wbg_gpu_aa311a9494720027: function(arg0) {
                const ret = arg0.gpu;
                return ret;
            },
            __wbg_has_47b8eb16db92789a: function(arg0, arg1, arg2) {
                const ret = arg0.has(getStringFromWasm0(arg1, arg2));
                return ret;
            },
            __wbg_info_84c3d8389e807255: function(arg0) {
                const ret = arg0.info;
                return ret;
            },
            __wbg_instanceof_File_8b277b2875442560: function(arg0) {
                let result;
                try {
                    result = arg0 instanceof File;
                } catch (_) {
                    result = false;
                }
                const ret = result;
                return ret;
            },
            __wbg_instanceof_GpuOutOfMemoryError_72d4f143d9ec20cb: function(arg0) {
                let result;
                try {
                    result = arg0 instanceof GPUOutOfMemoryError;
                } catch (_) {
                    result = false;
                }
                const ret = result;
                return ret;
            },
            __wbg_instanceof_GpuValidationError_cdb716bc3a7ed585: function(arg0) {
                let result;
                try {
                    result = arg0 instanceof GPUValidationError;
                } catch (_) {
                    result = false;
                }
                const ret = result;
                return ret;
            },
            __wbg_instanceof_Uint32Array_ba721c3060d01f9a: function(arg0) {
                let result;
                try {
                    result = arg0 instanceof Uint32Array;
                } catch (_) {
                    result = false;
                }
                const ret = result;
                return ret;
            },
            __wbg_instanceof_Uint8Array_d7aeb0dcb3108fea: function(arg0) {
                let result;
                try {
                    result = arg0 instanceof Uint8Array;
                } catch (_) {
                    result = false;
                }
                const ret = result;
                return ret;
            },
            __wbg_instanceof_WorkerGlobalScope_a8f1cd8c19b6daec: function(arg0) {
                let result;
                try {
                    result = arg0 instanceof WorkerGlobalScope;
                } catch (_) {
                    result = false;
                }
                const ret = result;
                return ret;
            },
            __wbg_isArray_bcf1376d0d732d08: function(arg0) {
                const ret = Array.isArray(arg0);
                return ret;
            },
            __wbg_isFallbackAdapter_b70ad418e985d5d4: function(arg0) {
                const ret = arg0.isFallbackAdapter;
                return ret;
            },
            __wbg_label_b4e9fa173fb30ad5: function(arg0, arg1) {
                const ret = arg1.label;
                const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                const len1 = WASM_VECTOR_LEN;
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 1, len1, true);
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 0, ptr1, true);
            },
            __wbg_length_186163212ffe79c3: function(arg0) {
                const ret = arg0.length;
                return ret;
            },
            __wbg_length_b03a0fabb109b1e9: function(arg0) {
                const ret = arg0.length;
                return ret;
            },
            __wbg_length_c702d06d28b96b72: function(arg0) {
                const ret = arg0.length;
                return ret;
            },
            __wbg_limits_06ac8ea738a0d93e: function(arg0) {
                const ret = arg0.limits;
                return ret;
            },
            __wbg_limits_7f838192fdb36f0a: function(arg0) {
                const ret = arg0.limits;
                return ret;
            },
            __wbg_lost_b5bea941ce66b09b: function(arg0) {
                const ret = arg0.lost;
                return ret;
            },
            __wbg_mapAsync_84aeaa5780c9b8c7: function(arg0, arg1, arg2, arg3) {
                const ret = arg0.mapAsync(arg1 >>> 0, arg2, arg3);
                return ret;
            },
            __wbg_maxBindGroupsPlusVertexBuffers_5a483d2af94e57bc: function(arg0) {
                const ret = arg0.maxBindGroupsPlusVertexBuffers;
                return ret;
            },
            __wbg_maxBindGroups_8280e3693e832071: function(arg0) {
                const ret = arg0.maxBindGroups;
                return ret;
            },
            __wbg_maxBindingsPerBindGroup_872ae44e536b19a5: function(arg0) {
                const ret = arg0.maxBindingsPerBindGroup;
                return ret;
            },
            __wbg_maxBufferSize_9dae4d9428e42f10: function(arg0) {
                const ret = arg0.maxBufferSize;
                return ret;
            },
            __wbg_maxColorAttachmentBytesPerSample_12d8884108587e97: function(arg0) {
                const ret = arg0.maxColorAttachmentBytesPerSample;
                return ret;
            },
            __wbg_maxColorAttachments_deb9217288cb10c6: function(arg0) {
                const ret = arg0.maxColorAttachments;
                return ret;
            },
            __wbg_maxComputeInvocationsPerWorkgroup_c4b13a829ed0b259: function(arg0) {
                const ret = arg0.maxComputeInvocationsPerWorkgroup;
                return ret;
            },
            __wbg_maxComputeWorkgroupSizeX_91c35c8e026d4b2e: function(arg0) {
                const ret = arg0.maxComputeWorkgroupSizeX;
                return ret;
            },
            __wbg_maxComputeWorkgroupSizeY_961e4fb0ccb8e424: function(arg0) {
                const ret = arg0.maxComputeWorkgroupSizeY;
                return ret;
            },
            __wbg_maxComputeWorkgroupSizeZ_62c453c3b2746fe1: function(arg0) {
                const ret = arg0.maxComputeWorkgroupSizeZ;
                return ret;
            },
            __wbg_maxComputeWorkgroupStorageSize_dcf9113c2281aa6c: function(arg0) {
                const ret = arg0.maxComputeWorkgroupStorageSize;
                return ret;
            },
            __wbg_maxComputeWorkgroupsPerDimension_c8e2df553b22565e: function(arg0) {
                const ret = arg0.maxComputeWorkgroupsPerDimension;
                return ret;
            },
            __wbg_maxDynamicStorageBuffersPerPipelineLayout_43810e253385b7f5: function(arg0) {
                const ret = arg0.maxDynamicStorageBuffersPerPipelineLayout;
                return ret;
            },
            __wbg_maxDynamicUniformBuffersPerPipelineLayout_e160bf315957a3a1: function(arg0) {
                const ret = arg0.maxDynamicUniformBuffersPerPipelineLayout;
                return ret;
            },
            __wbg_maxInterStageShaderVariables_62a6f8974aa80170: function(arg0) {
                const ret = arg0.maxInterStageShaderVariables;
                return ret;
            },
            __wbg_maxSampledTexturesPerShaderStage_45931d0d0e425368: function(arg0) {
                const ret = arg0.maxSampledTexturesPerShaderStage;
                return ret;
            },
            __wbg_maxSamplersPerShaderStage_fd87b1b55a1bce03: function(arg0) {
                const ret = arg0.maxSamplersPerShaderStage;
                return ret;
            },
            __wbg_maxStorageBufferBindingSize_bec702c6fccfd8d5: function(arg0) {
                const ret = arg0.maxStorageBufferBindingSize;
                return ret;
            },
            __wbg_maxStorageBuffersPerShaderStage_36af4d1cf6b73e49: function(arg0) {
                const ret = arg0.maxStorageBuffersPerShaderStage;
                return ret;
            },
            __wbg_maxStorageTexturesPerShaderStage_bf0523882733deac: function(arg0) {
                const ret = arg0.maxStorageTexturesPerShaderStage;
                return ret;
            },
            __wbg_maxTextureArrayLayers_7c675fa8f48e7e97: function(arg0) {
                const ret = arg0.maxTextureArrayLayers;
                return ret;
            },
            __wbg_maxTextureDimension1D_bb69683afe97bf80: function(arg0) {
                const ret = arg0.maxTextureDimension1D;
                return ret;
            },
            __wbg_maxTextureDimension2D_cee54c433bf3b9c1: function(arg0) {
                const ret = arg0.maxTextureDimension2D;
                return ret;
            },
            __wbg_maxTextureDimension3D_ae26b58b1450c99a: function(arg0) {
                const ret = arg0.maxTextureDimension3D;
                return ret;
            },
            __wbg_maxUniformBufferBindingSize_00f780f64f0dd7c4: function(arg0) {
                const ret = arg0.maxUniformBufferBindingSize;
                return ret;
            },
            __wbg_maxUniformBuffersPerShaderStage_2c2054e9d96df7ad: function(arg0) {
                const ret = arg0.maxUniformBuffersPerShaderStage;
                return ret;
            },
            __wbg_maxVertexAttributes_425aa710b80da882: function(arg0) {
                const ret = arg0.maxVertexAttributes;
                return ret;
            },
            __wbg_maxVertexBufferArrayStride_8f0c56e46eba7c97: function(arg0) {
                const ret = arg0.maxVertexBufferArrayStride;
                return ret;
            },
            __wbg_maxVertexBuffers_473f2615aa5963dd: function(arg0) {
                const ret = arg0.maxVertexBuffers;
                return ret;
            },
            __wbg_message_0c79c7c15b1865af: function(arg0, arg1) {
                const ret = arg1.message;
                const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                const len1 = WASM_VECTOR_LEN;
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 1, len1, true);
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 0, ptr1, true);
            },
            __wbg_message_bb4d389df9355dd2: function(arg0, arg1) {
                const ret = arg1.message;
                const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                const len1 = WASM_VECTOR_LEN;
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 1, len1, true);
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 0, ptr1, true);
            },
            __wbg_minStorageBufferOffsetAlignment_f9ce2fe03a21a2e4: function(arg0) {
                const ret = arg0.minStorageBufferOffsetAlignment;
                return ret;
            },
            __wbg_minUniformBufferOffsetAlignment_bca4b75f696bbf11: function(arg0) {
                const ret = arg0.minUniformBufferOffsetAlignment;
                return ret;
            },
            __wbg_name_f721590be23206c9: function(arg0, arg1) {
                const ret = arg1.name;
                const ptr1 = passStringToWasm0(ret, wasm.__wbindgen_malloc, wasm.__wbindgen_realloc);
                const len1 = WASM_VECTOR_LEN;
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 1, len1, true);
                getDataViewMemory0().setInt32((arg0 >>> 0) + 4 * 0, ptr1, true);
            },
            __wbg_navigator_9641ab32fa612dd1: function(arg0) {
                const ret = arg0.navigator;
                return ret;
            },
            __wbg_navigator_c17f443a6fe5d38d: function(arg0) {
                const ret = arg0.navigator;
                return ret;
            },
            __wbg_new_13de428334042d26: function(arg0) {
                const ret = new Uint8Array(arg0);
                return ret;
            },
            __wbg_new_2bfd0f45e60518b1: function() { return handleError(function (arg0, arg1) {
                const ret = new OffscreenCanvas(arg0 >>> 0, arg1 >>> 0);
                return ret;
            }, arguments); },
            __wbg_new_37eb45aaf5eeb820: function() {
                const ret = new Array();
                return ret;
            },
            __wbg_new_787b9fb330d55d78: function(arg0, arg1) {
                const ret = new Error(getStringFromWasm0(arg0, arg1));
                return ret;
            },
            __wbg_new_cd4348290afae586: function() {
                const ret = new Object();
                return ret;
            },
            __wbg_new_f2c208823248a2e7: function() { return handleError(function () {
                const ret = new FileReaderSync();
                return ret;
            }, arguments); },
            __wbg_new_from_slice_3512352010266e02: function(arg0, arg1) {
                const ret = new Uint32Array(getArrayU32FromWasm0(arg0, arg1));
                return ret;
            },
            __wbg_new_from_slice_b8daf545a41c6aa0: function(arg0, arg1) {
                const ret = new Uint8Array(getArrayU8FromWasm0(arg0, arg1));
                return ret;
            },
            __wbg_new_typed_6b60b99917da27d6: function() {
                const ret = new Object();
                return ret;
            },
            __wbg_new_typed_e09da9dae6ee5935: function(arg0, arg1) {
                try {
                    var state0 = {a: arg0, b: arg1};
                    var cb0 = (arg0, arg1) => {
                        const a = state0.a;
                        state0.a = 0;
                        try {
                            return wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___js_sys_2f80677e0f109796___Function_fn_wasm_bindgen_ef21a608bbbc3ce4___JsValue_____wasm_bindgen_ef21a608bbbc3ce4___sys__Undefined___js_sys_2f80677e0f109796___Function_fn_wasm_bindgen_ef21a608bbbc3ce4___JsValue_____wasm_bindgen_ef21a608bbbc3ce4___sys__Undefined_______true_(a, state0.b, arg0, arg1);
                        } finally {
                            state0.a = a;
                        }
                    };
                    const ret = new Promise(cb0);
                    return ret;
                } finally {
                    state0.a = 0;
                }
            },
            __wbg_new_with_byte_offset_and_length_3cd32055a417f095: function(arg0, arg1, arg2) {
                const ret = new Uint8Array(arg0, arg1 >>> 0, arg2 >>> 0);
                return ret;
            },
            __wbg_now_e7c6795a7f81e10f: function(arg0) {
                const ret = arg0.now();
                return ret;
            },
            __wbg_onSubmittedWorkDone_f62945abb48d8a84: function(arg0) {
                const ret = arg0.onSubmittedWorkDone();
                return ret;
            },
            __wbg_performance_7e4e4494fdc9d07a: function(arg0) {
                const ret = arg0.performance;
                return ret;
            },
            __wbg_popErrorScope_cc6d6ccf22baf4b0: function(arg0) {
                const ret = arg0.popErrorScope();
                return ret;
            },
            __wbg_prototypesetcall_13162965d1fe7aa3: function(arg0, arg1, arg2) {
                Uint8Array.prototype.set.call(getArrayU8FromWasm0(arg0, arg1), arg2);
            },
            __wbg_prototypesetcall_4aea6470234c8414: function(arg0, arg1, arg2) {
                Uint32Array.prototype.set.call(getArrayU32FromWasm0(arg0, arg1), arg2);
            },
            __wbg_pushErrorScope_efdacf97dcba3b94: function(arg0, arg1) {
                arg0.pushErrorScope(__wbindgen_enum_GpuErrorFilter[arg1]);
            },
            __wbg_push_c9f4893fc209f768: function(arg0, arg1) {
                const ret = arg0.push(arg1);
                return ret;
            },
            __wbg_queueMicrotask_1e8503a8a690f0a3: function(arg0) {
                const ret = arg0.queueMicrotask;
                return ret;
            },
            __wbg_queueMicrotask_4a1a4d8dd332373b: function(arg0) {
                queueMicrotask(arg0);
            },
            __wbg_queue_41b76331de876d9d: function(arg0) {
                const ret = arg0.queue;
                return ret;
            },
            __wbg_readAsArrayBuffer_b7018416df375ab3: function() { return handleError(function (arg0, arg1) {
                const ret = arg0.readAsArrayBuffer(arg1);
                return ret;
            }, arguments); },
            __wbg_reason_9ebfbaed7b40f058: function(arg0) {
                const ret = arg0.reason;
                return (__wbindgen_enum_GpuDeviceLostReason.indexOf(ret) + 1 || 3) - 1;
            },
            __wbg_requestAdapter_b725cba92e32c4ce: function(arg0, arg1) {
                const ret = arg0.requestAdapter(arg1);
                return ret;
            },
            __wbg_requestDevice_45bc1149c3b98eaf: function(arg0, arg1) {
                const ret = arg0.requestDevice(arg1);
                return ret;
            },
            __wbg_resolveQuerySet_3eb16017fd6ef873: function(arg0, arg1, arg2, arg3, arg4, arg5) {
                arg0.resolveQuerySet(arg1, arg2 >>> 0, arg3 >>> 0, arg4, arg5 >>> 0);
            },
            __wbg_resolve_dbf78ab4942478b0: function(arg0) {
                const ret = Promise.resolve(arg0);
                return ret;
            },
            __wbg_setBindGroup_09aa10258bd4dc11: function(arg0, arg1, arg2) {
                arg0.setBindGroup(arg1 >>> 0, arg2);
            },
            __wbg_setPipeline_1368374122476dc8: function(arg0, arg1) {
                arg0.setPipeline(arg1);
            },
            __wbg_set_118fefd528ab0a79: function(arg0, arg1, arg2) {
                arg0.set(arg1, arg2 >>> 0);
            },
            __wbg_set_2793479888329cb6: function() { return handleError(function (arg0, arg1, arg2) {
                const ret = Reflect.set(arg0, arg1, arg2);
                return ret;
            }, arguments); },
            __wbg_set_access_46b3e62b6a30d608: function(arg0, arg1) {
                arg0.access = __wbindgen_enum_GpuStorageTextureAccess[arg1];
            },
            __wbg_set_beginning_of_pass_write_index_bda54c444871cf36: function(arg0, arg1) {
                arg0.beginningOfPassWriteIndex = arg1 >>> 0;
            },
            __wbg_set_bind_group_layouts_78efad321b8db306: function(arg0, arg1, arg2) {
                arg0.bindGroupLayouts = getArrayJsValueViewFromWasm0(arg1, arg2);
            },
            __wbg_set_binding_49121810d92bb656: function(arg0, arg1) {
                arg0.binding = arg1 >>> 0;
            },
            __wbg_set_binding_921af47b178839b7: function(arg0, arg1) {
                arg0.binding = arg1 >>> 0;
            },
            __wbg_set_buffer_e254d16772ccdf1f: function(arg0, arg1) {
                arg0.buffer = arg1;
            },
            __wbg_set_buffer_f0412de54dad59a0: function(arg0, arg1) {
                arg0.buffer = arg1;
            },
            __wbg_set_code_71b4a924b594417d: function(arg0, arg1, arg2) {
                arg0.code = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_compute_6328b3ac805fa957: function(arg0, arg1) {
                arg0.compute = arg1;
            },
            __wbg_set_count_c31ce44133f5b28b: function(arg0, arg1) {
                arg0.count = arg1 >>> 0;
            },
            __wbg_set_device_2b7e0e4f69784351: function(arg0, arg1) {
                arg0.device = arg1;
            },
            __wbg_set_end_of_pass_write_index_4b0931cfb0c1f44c: function(arg0, arg1) {
                arg0.endOfPassWriteIndex = arg1 >>> 0;
            },
            __wbg_set_entries_02ae66da25c9ddae: function(arg0, arg1, arg2) {
                arg0.entries = getArrayJsValueViewFromWasm0(arg1, arg2);
            },
            __wbg_set_entries_8036374af27741dc: function(arg0, arg1, arg2) {
                arg0.entries = getArrayJsValueViewFromWasm0(arg1, arg2);
            },
            __wbg_set_entry_point_79bb4d8fb01c97ec: function(arg0, arg1, arg2) {
                arg0.entryPoint = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_external_texture_34c43368e77cc844: function(arg0, arg1) {
                arg0.externalTexture = arg1;
            },
            __wbg_set_format_c1603ca98ab9cb13: function(arg0, arg1) {
                arg0.format = __wbindgen_enum_GpuTextureFormat[arg1];
            },
            __wbg_set_format_df8baca64e04f5ef: function(arg0, arg1) {
                arg0.format = __wbindgen_enum_GpuTextureFormat[arg1];
            },
            __wbg_set_has_dynamic_offset_0086bc7faede16d1: function(arg0, arg1) {
                arg0.hasDynamicOffset = arg1 !== 0;
            },
            __wbg_set_label_0b78f43973577425: function(arg0, arg1, arg2) {
                arg0.label = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_label_1d7c053bc726e08f: function(arg0, arg1, arg2) {
                arg0.label = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_label_1e431973068c0ea4: function(arg0, arg1, arg2) {
                arg0.label = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_label_2d3e4456ff9a120a: function(arg0, arg1, arg2) {
                arg0.label = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_label_89172d31c03b3375: function(arg0, arg1, arg2) {
                arg0.label = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_label_a71d5f5c41bed969: function(arg0, arg1, arg2) {
                arg0.label = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_label_d133ac18919ae10f: function(arg0, arg1, arg2) {
                arg0.label = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_label_dcaa5d479cbb5311: function(arg0, arg1, arg2) {
                arg0.label = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_label_e9f1af9890ad68b6: function(arg0, arg1, arg2) {
                arg0.label = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_label_ef8bfd8864e594a4: function(arg0, arg1, arg2) {
                arg0.label = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_label_f9171cd5c971dbf2: function(arg0, arg1, arg2) {
                arg0.label = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_layout_6b757fab7265d0f7: function(arg0, arg1) {
                arg0.layout = arg1;
            },
            __wbg_set_layout_bfddc4788acb0736: function(arg0, arg1) {
                arg0.layout = arg1;
            },
            __wbg_set_layout_gpu_auto_layout_mode_89827b74212f80b4: function(arg0, arg1) {
                arg0.layout = __wbindgen_enum_GpuAutoLayoutMode[arg1];
            },
            __wbg_set_mapped_at_creation_a4cd55019116b792: function(arg0, arg1) {
                arg0.mappedAtCreation = arg1 !== 0;
            },
            __wbg_set_min_binding_size_f64_2458ad9bffad7ea7: function(arg0, arg1) {
                arg0.minBindingSize = arg1;
            },
            __wbg_set_module_bffb3e27ccc03d8d: function(arg0, arg1) {
                arg0.module = arg1;
            },
            __wbg_set_multisampled_d385dcc24cbcdac9: function(arg0, arg1) {
                arg0.multisampled = arg1 !== 0;
            },
            __wbg_set_name_822e3903f3184979: function(arg0, arg1, arg2) {
                arg0.name = getStringFromWasm0(arg1, arg2);
            },
            __wbg_set_offset_f64_f65aa794a52b87dc: function(arg0, arg1) {
                arg0.offset = arg1;
            },
            __wbg_set_onuncapturederror_1a772a1feba5ec1d: function(arg0, arg1) {
                arg0.onuncapturederror = arg1;
            },
            __wbg_set_power_preference_06107ba643e66249: function(arg0, arg1) {
                arg0.powerPreference = __wbindgen_enum_GpuPowerPreference[arg1];
            },
            __wbg_set_query_set_a1af7e0b244eb437: function(arg0, arg1) {
                arg0.querySet = arg1;
            },
            __wbg_set_required_features_ef8aeb4d5f909e03: function(arg0, arg1, arg2) {
                arg0.requiredFeatures = getArrayJsValueViewFromWasm0(arg1, arg2);
            },
            __wbg_set_required_limits_a80a53fd4744ccb2: function(arg0, arg1) {
                arg0.requiredLimits = arg1;
            },
            __wbg_set_resource_d37005b6a3d3375f: function(arg0, arg1) {
                arg0.resource = arg1;
            },
            __wbg_set_resource_gpu_buffer_binding_8e9be21bc9a45330: function(arg0, arg1) {
                arg0.resource = arg1;
            },
            __wbg_set_resource_gpu_texture_view_e3bf3810e7168d2b: function(arg0, arg1) {
                arg0.resource = arg1;
            },
            __wbg_set_sample_type_660a4d77497517e2: function(arg0, arg1) {
                arg0.sampleType = __wbindgen_enum_GpuTextureSampleType[arg1];
            },
            __wbg_set_sampler_35b5b2e68532815b: function(arg0, arg1) {
                arg0.sampler = arg1;
            },
            __wbg_set_size_f64_04b949f2af8176ba: function(arg0, arg1) {
                arg0.size = arg1;
            },
            __wbg_set_size_f64_2418f77508fb05d7: function(arg0, arg1) {
                arg0.size = arg1;
            },
            __wbg_set_storage_texture_c2ed1f3eb327112e: function(arg0, arg1) {
                arg0.storageTexture = arg1;
            },
            __wbg_set_texture_39ac35f54ef4c3ba: function(arg0, arg1) {
                arg0.texture = arg1;
            },
            __wbg_set_timestamp_writes_90e77f617d9af260: function(arg0, arg1) {
                arg0.timestampWrites = arg1;
            },
            __wbg_set_type_4f916b69d83408df: function(arg0, arg1) {
                arg0.type = __wbindgen_enum_GpuQueryType[arg1];
            },
            __wbg_set_type_6cc967b44400577b: function(arg0, arg1) {
                arg0.type = __wbindgen_enum_GpuSamplerBindingType[arg1];
            },
            __wbg_set_type_dd6c71bc279b420e: function(arg0, arg1) {
                arg0.type = __wbindgen_enum_GpuBufferBindingType[arg1];
            },
            __wbg_set_usage_1d663151adcb7f1a: function(arg0, arg1) {
                arg0.usage = arg1 >>> 0;
            },
            __wbg_set_view_dimension_ce6e77a9eb67aa53: function(arg0, arg1) {
                arg0.viewDimension = __wbindgen_enum_GpuTextureViewDimension[arg1];
            },
            __wbg_set_view_dimension_d5c87d8c6f1266b5: function(arg0, arg1) {
                arg0.viewDimension = __wbindgen_enum_GpuTextureViewDimension[arg1];
            },
            __wbg_set_visibility_f68d6576737b8b45: function(arg0, arg1) {
                arg0.visibility = arg1 >>> 0;
            },
            __wbg_size_524ea4908379eb54: function(arg0) {
                const ret = arg0.size;
                return ret;
            },
            __wbg_size_9d1084e29743663c: function(arg0) {
                const ret = arg0.size;
                return ret;
            },
            __wbg_slice_b94f88ac0a502e53: function() { return handleError(function (arg0, arg1, arg2) {
                const ret = arg0.slice(arg1, arg2);
                return ret;
            }, arguments); },
            __wbg_static_accessor_GLOBAL_THIS_003ee833af9699fc: function() {
                const ret = typeof globalThis === 'undefined' ? undefined : globalThis;
                return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
            },
            __wbg_static_accessor_GLOBAL_e4293fb22cbe77da: function() {
                const ret = typeof global === 'undefined' ? undefined : global;
                return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
            },
            __wbg_static_accessor_SELF_53bb20457401453d: function() {
                const ret = typeof self === 'undefined' ? undefined : self;
                return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
            },
            __wbg_static_accessor_WINDOW_b5e0810bfecb7feb: function() {
                const ret = typeof window === 'undefined' ? undefined : window;
                return isLikeNone(ret) ? 0 : addToExternrefTable0(ret);
            },
            __wbg_subgroupMaxSize_b33b2d37e3f1f5f5: function(arg0) {
                const ret = arg0.subgroupMaxSize;
                return ret;
            },
            __wbg_subgroupMinSize_ff381626432f1cbc: function(arg0) {
                const ret = arg0.subgroupMinSize;
                return ret;
            },
            __wbg_submit_c4379e221512d3fa: function(arg0, arg1, arg2) {
                arg0.submit(getArrayJsValueViewFromWasm0(arg1, arg2));
            },
            __wbg_subtle_28bc23a1c3440ebf: function(arg0) {
                const ret = arg0.subtle;
                return ret;
            },
            __wbg_then_3a4f899454bcf8c9: function(arg0, arg1) {
                const ret = arg0.then(arg1);
                return ret;
            },
            __wbg_then_656f253a5dd7d8ea: function(arg0, arg1, arg2) {
                const ret = arg0.then(arg1, arg2);
                return ret;
            },
            __wbg_then_e3f7f2d365708be8: function(arg0, arg1) {
                const ret = arg0.then(arg1);
                return ret;
            },
            __wbg_unconfigure_7ca436ff70c0bcc3: function(arg0) {
                arg0.unconfigure();
            },
            __wbg_unmap_073211b910c6a369: function(arg0) {
                arg0.unmap();
            },
            __wbg_usage_81303cd46280f8aa: function(arg0) {
                const ret = arg0.usage;
                return ret;
            },
            __wbg_valueOf_2ad4a09774ac959e: function(arg0) {
                const ret = arg0.valueOf();
                return ret;
            },
            __wbg_writeBuffer_dbc00ede89a23b5e: function() { return handleError(function (arg0, arg1, arg2, arg3, arg4, arg5, arg6) {
                arg0.writeBuffer(arg1, arg2, getArrayU8FromWasm0(arg3, arg4), arg5, arg6);
            }, arguments); },
            __wbindgen_generic_0000000000000001: function(arg0, arg1) {
                // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [Externref], shim_idx: 18688, ret: Result(Unit), inner_ret: Some(Result(Unit)) }, mutable: true }) -> Externref`.
                const ret = makeMutClosure(arg0, arg1, wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wasm_bindgen_ef21a608bbbc3ce4___JsValue__core_d941ad8722425d2e___result__Result_____wasm_bindgen_ef21a608bbbc3ce4___JsError___true_);
                return ret;
            },
            __wbindgen_generic_0000000000000002: function(arg0, arg1) {
                // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("GPUDevice")], shim_idx: 24266, ret: Result(Unit), inner_ret: Some(Result(Unit)) }, mutable: true }) -> Externref`.
                const ret = makeMutClosure(arg0, arg1, wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wasm_bindgen_ef21a608bbbc3ce4___sys__JsNullable_wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuError__GpuError___core_d941ad8722425d2e___result__Result_____wasm_bindgen_ef21a608bbbc3ce4___JsError___true_);
                return ret;
            },
            __wbindgen_generic_0000000000000003: function(arg0, arg1) {
                // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("GPUDeviceLostInfo")], shim_idx: 24267, ret: Unit, inner_ret: Some(Unit) }, mutable: true }) -> Externref`.
                const ret = makeMutClosure(arg0, arg1, wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuDeviceLostInfo__GpuDeviceLostInfo______true_);
                return ret;
            },
            __wbindgen_generic_0000000000000004: function(arg0, arg1) {
                // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("GPUUncapturedErrorEvent")], shim_idx: 24267, ret: Unit, inner_ret: Some(Unit) }, mutable: true }) -> Externref`.
                const ret = makeMutClosure(arg0, arg1, wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuDeviceLostInfo__GpuDeviceLostInfo______true__81);
                return ret;
            },
            __wbindgen_generic_0000000000000005: function(arg0, arg1) {
                // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("any")], shim_idx: 24266, ret: Result(Unit), inner_ret: Some(Result(Unit)) }, mutable: true }) -> Externref`.
                const ret = makeMutClosure(arg0, arg1, wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wasm_bindgen_ef21a608bbbc3ce4___sys__JsNullable_wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuError__GpuError___core_d941ad8722425d2e___result__Result_____wasm_bindgen_ef21a608bbbc3ce4___JsError___true__82);
                return ret;
            },
            __wbindgen_generic_0000000000000006: function(arg0, arg1) {
                // Cast intrinsic for `Closure(Closure { owned: true, function: Function { arguments: [NamedExternref("undefined")], shim_idx: 24266, ret: Result(Unit), inner_ret: Some(Result(Unit)) }, mutable: true }) -> Externref`.
                const ret = makeMutClosure(arg0, arg1, wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wasm_bindgen_ef21a608bbbc3ce4___sys__JsNullable_wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuError__GpuError___core_d941ad8722425d2e___result__Result_____wasm_bindgen_ef21a608bbbc3ce4___JsError___true__83);
                return ret;
            },
            __wbindgen_generic_0000000000000007: function(arg0) {
                // Cast intrinsic for `F64 -> Externref`.
                const ret = arg0;
                return ret;
            },
            __wbindgen_generic_0000000000000008: function(arg0, arg1) {
                // Cast intrinsic for `Ref(Slice(U8)) -> NamedExternref("Uint8Array")`.
                const ret = getArrayU8FromWasm0(arg0, arg1);
                return ret;
            },
            __wbindgen_generic_0000000000000009: function(arg0, arg1) {
                // Cast intrinsic for `Ref(String) -> Externref`.
                const ret = getStringFromWasm0(arg0, arg1);
                return ret;
            },
            __wbindgen_generic_000000000000000a: function(arg0, arg1) {
                var v0 = getArrayU8FromWasm0(arg0, arg1).slice();
                wasm.__wbindgen_free(arg0, arg1 * 1, 1);
                // Cast intrinsic for `Vector(U8) -> Externref`.
                const ret = v0;
                return ret;
            },
            __wbindgen_init_externref_table: function() {
                const table = wasm.__wbindgen_externrefs;
                table.set(0, undefined);
                table.set(1024, undefined);
                table.set(1025, null);
                table.set(1026, true);
                table.set(1027, false);
            },
        };
        return {
            __proto__: null,
            "./engine_bg.js": import0,
        };
    }

    function wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuDeviceLostInfo__GpuDeviceLostInfo______true_(arg0, arg1, arg2) {
        wasm.wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuDeviceLostInfo__GpuDeviceLostInfo______true_(arg0, arg1, arg2);
    }

    function wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuDeviceLostInfo__GpuDeviceLostInfo______true__81(arg0, arg1, arg2) {
        wasm.wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuDeviceLostInfo__GpuDeviceLostInfo______true__81(arg0, arg1, arg2);
    }

    function wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wasm_bindgen_ef21a608bbbc3ce4___JsValue__core_d941ad8722425d2e___result__Result_____wasm_bindgen_ef21a608bbbc3ce4___JsError___true_(arg0, arg1, arg2) {
        const ret = wasm.wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wasm_bindgen_ef21a608bbbc3ce4___JsValue__core_d941ad8722425d2e___result__Result_____wasm_bindgen_ef21a608bbbc3ce4___JsError___true_(arg0, arg1, arg2);
        if (ret[1]) {
            throw takeFromExternrefTable0(ret[0]);
        }
    }

    function wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wasm_bindgen_ef21a608bbbc3ce4___sys__JsNullable_wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuError__GpuError___core_d941ad8722425d2e___result__Result_____wasm_bindgen_ef21a608bbbc3ce4___JsError___true_(arg0, arg1, arg2) {
        const ret = wasm.wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wasm_bindgen_ef21a608bbbc3ce4___sys__JsNullable_wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuError__GpuError___core_d941ad8722425d2e___result__Result_____wasm_bindgen_ef21a608bbbc3ce4___JsError___true_(arg0, arg1, arg2);
        if (ret[1]) {
            throw takeFromExternrefTable0(ret[0]);
        }
    }

    function wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wasm_bindgen_ef21a608bbbc3ce4___sys__JsNullable_wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuError__GpuError___core_d941ad8722425d2e___result__Result_____wasm_bindgen_ef21a608bbbc3ce4___JsError___true__82(arg0, arg1, arg2) {
        const ret = wasm.wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wasm_bindgen_ef21a608bbbc3ce4___sys__JsNullable_wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuError__GpuError___core_d941ad8722425d2e___result__Result_____wasm_bindgen_ef21a608bbbc3ce4___JsError___true__82(arg0, arg1, arg2);
        if (ret[1]) {
            throw takeFromExternrefTable0(ret[0]);
        }
    }

    function wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wasm_bindgen_ef21a608bbbc3ce4___sys__JsNullable_wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuError__GpuError___core_d941ad8722425d2e___result__Result_____wasm_bindgen_ef21a608bbbc3ce4___JsError___true__83(arg0, arg1, arg2) {
        const ret = wasm.wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___wasm_bindgen_ef21a608bbbc3ce4___sys__JsNullable_wgpu_10c668d2ab6cd71b___backend__webgpu__webgpu_sys__gen_GpuError__GpuError___core_d941ad8722425d2e___result__Result_____wasm_bindgen_ef21a608bbbc3ce4___JsError___true__83(arg0, arg1, arg2);
        if (ret[1]) {
            throw takeFromExternrefTable0(ret[0]);
        }
    }

    function wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___js_sys_2f80677e0f109796___Function_fn_wasm_bindgen_ef21a608bbbc3ce4___JsValue_____wasm_bindgen_ef21a608bbbc3ce4___sys__Undefined___js_sys_2f80677e0f109796___Function_fn_wasm_bindgen_ef21a608bbbc3ce4___JsValue_____wasm_bindgen_ef21a608bbbc3ce4___sys__Undefined_______true_(arg0, arg1, arg2, arg3) {
        wasm.wasm_bindgen_ef21a608bbbc3ce4___convert__closures_____invoke___js_sys_2f80677e0f109796___Function_fn_wasm_bindgen_ef21a608bbbc3ce4___JsValue_____wasm_bindgen_ef21a608bbbc3ce4___sys__Undefined___js_sys_2f80677e0f109796___Function_fn_wasm_bindgen_ef21a608bbbc3ce4___JsValue_____wasm_bindgen_ef21a608bbbc3ce4___sys__Undefined_______true_(arg0, arg1, arg2, arg3);
    }


    const __wbindgen_enum_GpuAutoLayoutMode = ["auto"];


    const __wbindgen_enum_GpuBufferBindingType = ["uniform", "storage", "read-only-storage"];


    const __wbindgen_enum_GpuDeviceLostReason = ["unknown", "destroyed"];


    const __wbindgen_enum_GpuErrorFilter = ["validation", "out-of-memory", "internal"];


    const __wbindgen_enum_GpuPowerPreference = ["low-power", "high-performance"];


    const __wbindgen_enum_GpuQueryType = ["occlusion", "timestamp"];


    const __wbindgen_enum_GpuSamplerBindingType = ["filtering", "non-filtering", "comparison"];


    const __wbindgen_enum_GpuStorageTextureAccess = ["write-only", "read-only", "read-write"];


    const __wbindgen_enum_GpuTextureFormat = ["r8unorm", "r8snorm", "r8uint", "r8sint", "r16unorm", "r16snorm", "r16uint", "r16sint", "r16float", "rg8unorm", "rg8snorm", "rg8uint", "rg8sint", "r32uint", "r32sint", "r32float", "rg16unorm", "rg16snorm", "rg16uint", "rg16sint", "rg16float", "rgba8unorm", "rgba8unorm-srgb", "rgba8snorm", "rgba8uint", "rgba8sint", "bgra8unorm", "bgra8unorm-srgb", "rgb9e5ufloat", "rgb10a2uint", "rgb10a2unorm", "rg11b10ufloat", "rg32uint", "rg32sint", "rg32float", "rgba16unorm", "rgba16snorm", "rgba16uint", "rgba16sint", "rgba16float", "rgba32uint", "rgba32sint", "rgba32float", "stencil8", "depth16unorm", "depth24plus", "depth24plus-stencil8", "depth32float", "depth32float-stencil8", "bc1-rgba-unorm", "bc1-rgba-unorm-srgb", "bc2-rgba-unorm", "bc2-rgba-unorm-srgb", "bc3-rgba-unorm", "bc3-rgba-unorm-srgb", "bc4-r-unorm", "bc4-r-snorm", "bc5-rg-unorm", "bc5-rg-snorm", "bc6h-rgb-ufloat", "bc6h-rgb-float", "bc7-rgba-unorm", "bc7-rgba-unorm-srgb", "etc2-rgb8unorm", "etc2-rgb8unorm-srgb", "etc2-rgb8a1unorm", "etc2-rgb8a1unorm-srgb", "etc2-rgba8unorm", "etc2-rgba8unorm-srgb", "eac-r11unorm", "eac-r11snorm", "eac-rg11unorm", "eac-rg11snorm", "astc-4x4-unorm", "astc-4x4-unorm-srgb", "astc-5x4-unorm", "astc-5x4-unorm-srgb", "astc-5x5-unorm", "astc-5x5-unorm-srgb", "astc-6x5-unorm", "astc-6x5-unorm-srgb", "astc-6x6-unorm", "astc-6x6-unorm-srgb", "astc-8x5-unorm", "astc-8x5-unorm-srgb", "astc-8x6-unorm", "astc-8x6-unorm-srgb", "astc-8x8-unorm", "astc-8x8-unorm-srgb", "astc-10x5-unorm", "astc-10x5-unorm-srgb", "astc-10x6-unorm", "astc-10x6-unorm-srgb", "astc-10x8-unorm", "astc-10x8-unorm-srgb", "astc-10x10-unorm", "astc-10x10-unorm-srgb", "astc-12x10-unorm", "astc-12x10-unorm-srgb", "astc-12x12-unorm", "astc-12x12-unorm-srgb"];


    const __wbindgen_enum_GpuTextureSampleType = ["float", "unfilterable-float", "depth", "sint", "uint"];


    const __wbindgen_enum_GpuTextureViewDimension = ["1d", "2d", "2d-array", "cube", "cube-array", "3d"];
    const BrowserCheckpointFinalization = (typeof FinalizationRegistry === 'undefined')
        ? { register: () => {}, unregister: () => {} }
        : new FinalizationRegistry(ptr => wasm.__wbg_browsercheckpoint_free(ptr, 1));
    const BrowserImageFinalization = (typeof FinalizationRegistry === 'undefined')
        ? { register: () => {}, unregister: () => {} }
        : new FinalizationRegistry(ptr => wasm.__wbg_browserimage_free(ptr, 1));
    const BrowserPreviewFinalization = (typeof FinalizationRegistry === 'undefined')
        ? { register: () => {}, unregister: () => {} }
        : new FinalizationRegistry(ptr => wasm.__wbg_browserpreview_free(ptr, 1));
    const BrowserRetouchFinalization = (typeof FinalizationRegistry === 'undefined')
        ? { register: () => {}, unregister: () => {} }
        : new FinalizationRegistry(ptr => wasm.__wbg_browserretouch_free(ptr, 1));
    const BrowserSceneFinalization = (typeof FinalizationRegistry === 'undefined')
        ? { register: () => {}, unregister: () => {} }
        : new FinalizationRegistry(ptr => wasm.__wbg_browserscene_free(ptr, 1));
    const BrowserStackerFinalization = (typeof FinalizationRegistry === 'undefined')
        ? { register: () => {}, unregister: () => {} }
        : new FinalizationRegistry(ptr => wasm.__wbg_browserstacker_free(ptr, 1));
    const CheckpointStreamFinalization = (typeof FinalizationRegistry === 'undefined')
        ? { register: () => {}, unregister: () => {} }
        : new FinalizationRegistry(ptr => wasm.__wbg_checkpointstream_free(ptr, 1));
    const StackTaskFinalization = (typeof FinalizationRegistry === 'undefined')
        ? { register: () => {}, unregister: () => {} }
        : new FinalizationRegistry(ptr => wasm.__wbg_stacktask_free(ptr, 1));
    const WiggleSourceFinalization = (typeof FinalizationRegistry === 'undefined')
        ? { register: () => {}, unregister: () => {} }
        : new FinalizationRegistry(ptr => wasm.__wbg_wigglesource_free(ptr, 1));

    function addToExternrefTable0(obj) {
        const idx = wasm.__externref_table_alloc();
        wasm.__wbindgen_externrefs.set(idx, obj);
        return idx;
    }

    function _assertClass(instance, klass) {
        if (!(instance instanceof klass)) {
            throw new Error(`expected instance of ${klass.name}`);
        }
    }

    const CLOSURE_DTORS = (typeof FinalizationRegistry === 'undefined')
        ? { register: () => {}, unregister: () => {} }
        : new FinalizationRegistry(state => wasm.__wbindgen_destroy_closure(state.a, state.b));

    function debugString(val) {
        switch (typeof val) {
            // primitive types
            case 'number':
            case 'boolean':
            case 'undefined':
            return `${val}`;
            case 'string':
            return JSON.stringify(val);
            case 'bigint':
            return `${val}n`;
            case 'symbol':
            return val.description !== undefined
                ? `Symbol(${val.description})`
                : 'Symbol';
            case 'function':
            return typeof val.name === 'string' && val.name !== ''
                ? `Function(${val.name})`
                : 'Function';
            case 'object': {
                if (val === null) {
                    return 'null';
                }
                // objects
                if (Array.isArray(val)) {
                    return '[' + Array.from(val, debugString).join(', ') + ']';
                }
                // errors
                if (val instanceof Error) {
                    return `${val.name}: ${val.message}\n${val.stack}`;
                }

                const toStringOutput = toString.call(val);
                // Test for built-in
                const className = /\[object ([^\]]+)\]/.exec(toStringOutput)?.[1];

                // Failed to match the standard '[object ClassName]'
                if (className === undefined) {
                    return toStringOutput;
                }
                if (className === 'Object') {
                    // we're a user defined class or Object
                    // JSON.stringify avoids problems with cycles, and is generally much
                    // easier than looping through ownProperties of `val`.
                    try {
                        return 'Object(' + JSON.stringify(val) + ')';
                    } catch (_) {
                        return 'Object';
                    }
                }
                // TODO we could test for more things here, like `Set`s and `Map`s.
                return className;
            }
            // Per MDN: 'This list of values is exhaustive.'
            // https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Operators/typeof#description
        }
    }

    function getArrayF32FromWasm0(ptr, len) {
        ptr = ptr >>> 0;
        return getFloat32ArrayMemory0().subarray(ptr / 4, ptr / 4 + len);
    }

    function getArrayJsValueViewFromWasm0(ptr, len) {
        ptr = ptr >>> 0;
        const mem = getDataViewMemory0();
        const result = [];
        for (let i = ptr; i < ptr + 4 * len; i += 4) {
            result.push(wasm.__wbindgen_externrefs.get(mem.getUint32(i, true)));
        }
        return result;
    }

    function getArrayU32FromWasm0(ptr, len) {
        ptr = ptr >>> 0;
        return getUint32ArrayMemory0().subarray(ptr / 4, ptr / 4 + len);
    }

    function getArrayU8FromWasm0(ptr, len) {
        ptr = ptr >>> 0;
        return getUint8ArrayMemory0().subarray(ptr / 1, ptr / 1 + len);
    }

    let cachedDataViewMemory0 = null;
    function getDataViewMemory0() {
        if (cachedDataViewMemory0 === null || cachedDataViewMemory0.buffer.detached === true || (cachedDataViewMemory0.buffer.detached === undefined && cachedDataViewMemory0.buffer !== wasm.memory.buffer)) {
            cachedDataViewMemory0 = new DataView(wasm.memory.buffer);
        }
        return cachedDataViewMemory0;
    }

    let cachedFloat32ArrayMemory0 = null;
    function getFloat32ArrayMemory0() {
        if (cachedFloat32ArrayMemory0 === null || cachedFloat32ArrayMemory0.byteLength === 0) {
            cachedFloat32ArrayMemory0 = new Float32Array(wasm.memory.buffer);
        }
        return cachedFloat32ArrayMemory0;
    }

    function getStringFromWasm0(ptr, len) {
        ptr = ptr >>> 0;
        return decodeText(getUint8ArrayMemory0().subarray(ptr, ptr + len));
    }

    let cachedUint32ArrayMemory0 = null;
    function getUint32ArrayMemory0() {
        if (cachedUint32ArrayMemory0 === null || cachedUint32ArrayMemory0.byteLength === 0) {
            cachedUint32ArrayMemory0 = new Uint32Array(wasm.memory.buffer);
        }
        return cachedUint32ArrayMemory0;
    }

    let cachedUint8ArrayMemory0 = null;
    function getUint8ArrayMemory0() {
        if (cachedUint8ArrayMemory0 === null || cachedUint8ArrayMemory0.byteLength === 0) {
            cachedUint8ArrayMemory0 = new Uint8Array(wasm.memory.buffer);
        }
        return cachedUint8ArrayMemory0;
    }

    function handleError(f, args) {
        try {
            return f.apply(this, args);
        } catch (e) {
            const idx = addToExternrefTable0(e);
            wasm.__wbindgen_exn_store(idx);
        }
    }

    function isLikeNone(x) {
        return x === undefined || x === null;
    }

    function makeMutClosure(arg0, arg1, f) {
        const state = { a: arg0, b: arg1, cnt: 1 };
        const real = (...args) => {

            // First up with a closure we increment the internal reference
            // count. This ensures that the Rust closure environment won't
            // be deallocated while we're invoking it.
            state.cnt++;
            const a = state.a;
            state.a = 0;
            try {
                return f(a, state.b, ...args);
            } finally {
                state.a = a;
                real._wbg_cb_unref();
            }
        };
        real._wbg_cb_unref = () => {
            if (--state.cnt === 0) {
                wasm.__wbindgen_destroy_closure(state.a, state.b);
                state.a = 0;
                CLOSURE_DTORS.unregister(state);
            }
        };
        CLOSURE_DTORS.register(real, state, state);
        return real;
    }

    function passArray32ToWasm0(arg, malloc) {
        const ptr = malloc(arg.length * 4, 4) >>> 0;
        getUint32ArrayMemory0().set(arg, ptr / 4);
        WASM_VECTOR_LEN = arg.length;
        return ptr;
    }

    function passArray8ToWasm0(arg, malloc) {
        const ptr = malloc(arg.length * 1, 1) >>> 0;
        getUint8ArrayMemory0().set(arg, ptr / 1);
        WASM_VECTOR_LEN = arg.length;
        return ptr;
    }

    function passArrayF32ToWasm0(arg, malloc) {
        const ptr = malloc(arg.length * 4, 4) >>> 0;
        getFloat32ArrayMemory0().set(arg, ptr / 4);
        WASM_VECTOR_LEN = arg.length;
        return ptr;
    }

    function passArrayJsValueToWasm0(array, malloc) {
        const ptr = malloc(array.length * 4, 4) >>> 0;
        for (let i = 0; i < array.length; i++) {
            const add = addToExternrefTable0(array[i]);
            getDataViewMemory0().setUint32(ptr + 4 * i, add, true);
        }
        WASM_VECTOR_LEN = array.length;
        return ptr;
    }

    function passStringToWasm0(arg, malloc, realloc) {
        if (realloc === undefined) {
            const buf = cachedTextEncoder.encode(arg);
            const ptr = malloc(buf.length, 1) >>> 0;
            getUint8ArrayMemory0().subarray(ptr, ptr + buf.length).set(buf);
            WASM_VECTOR_LEN = buf.length;
            return ptr;
        }

        let len = arg.length;
        let ptr = malloc(len, 1) >>> 0;

        const mem = getUint8ArrayMemory0();

        let offset = 0;

        for (; offset < len; offset++) {
            const code = arg.charCodeAt(offset);
            if (code > 0x7F) break;
            mem[ptr + offset] = code;
        }
        if (offset !== len) {
            if (offset !== 0) {
                arg = arg.slice(offset);
            }
            ptr = realloc(ptr, len, len = offset + arg.length * 3, 1) >>> 0;
            const view = getUint8ArrayMemory0().subarray(ptr + offset, ptr + len);
            const ret = cachedTextEncoder.encodeInto(arg, view);

            offset += ret.written;
            ptr = realloc(ptr, len, offset, 1) >>> 0;
        }

        WASM_VECTOR_LEN = offset;
        return ptr;
    }

    function takeFromExternrefTable0(idx) {
        const value = wasm.__wbindgen_externrefs.get(idx);
        wasm.__externref_table_dealloc(idx);
        return value;
    }

    let cachedTextDecoder = new TextDecoder('utf-8', { ignoreBOM: true });
    cachedTextDecoder.decode();
    function decodeText(bytes) {
        return cachedTextDecoder.decode(bytes);
    }

    const cachedTextEncoder = new TextEncoder();

    if (!('encodeInto' in cachedTextEncoder)) {
        cachedTextEncoder.encodeInto = function (arg, view) {
            const buf = cachedTextEncoder.encode(arg);
            view.set(buf);
            return {
                read: arg.length,
                written: buf.length
            };
        };
    }

    let WASM_VECTOR_LEN = 0;

    let wasmModule, wasmInstance, wasm;
    function __wbg_finalize_init(instance, module) {
        wasmInstance = instance;
        wasm = instance.exports;
        wasmModule = module;
        cachedDataViewMemory0 = null;
        cachedFloat32ArrayMemory0 = null;
        cachedUint32ArrayMemory0 = null;
        cachedUint8ArrayMemory0 = null;
        wasm.__wasm_call_ctors();
    wasm.__wbindgen_start();
        return wasm;
    }

    async function __wbg_load(module, imports) {
        if (typeof Response === 'function' && module instanceof Response) {
            if (!module.ok) {
                throw new Error(`failed to fetch Wasm: ${module.status} ${module.statusText} fetching '${module.url}'`);
            }

            if (typeof WebAssembly.instantiateStreaming === 'function') {
                try {
                    return await WebAssembly.instantiateStreaming(module, imports);
                } catch (e) {
                    const validResponse = expectedResponseType(module.type);

                    if (validResponse && module.headers.get('Content-Type') !== 'application/wasm') {
                        console.warn("`WebAssembly.instantiateStreaming` failed because your server does not serve Wasm with `application/wasm` MIME type. Falling back to `WebAssembly.instantiate` which is slower. Original error:\n", e);

                    } else { throw e; }
                }
            }

            const bytes = await module.arrayBuffer();
            return await WebAssembly.instantiate(bytes, imports);
        } else {
            const instance = await WebAssembly.instantiate(module, imports);

            if (instance instanceof WebAssembly.Instance) {
                return { instance, module };
            } else {
                return instance;
            }
        }

        function expectedResponseType(type) {
            switch (type) {
                case 'basic': case 'cors': case 'default': return true;
            }
            return false;
        }
    }

    function initSync(module) {
        if (wasm !== undefined) return wasm;


        if (module !== undefined) {
            if (Object.getPrototypeOf(module) === Object.prototype) {
                ({module} = module)
            } else {
                console.warn('using deprecated parameters for `initSync()`; pass a single object instead')
            }
        }

        const imports = __wbg_get_imports();
        if (!(module instanceof WebAssembly.Module)) {
            module = new WebAssembly.Module(module);
        }
        const instance = new WebAssembly.Instance(module, imports);
        return __wbg_finalize_init(instance, module);
    }

    let __wbg_init_promise;
    async function __wbg_init(module_or_path) {
        if (wasm !== undefined) return wasm;
        if (__wbg_init_promise === undefined) {
            __wbg_init_promise = __wbg_init_once(module_or_path);
            __wbg_init_promise.catch(() => { __wbg_init_promise = undefined; });
        }
        return __wbg_init_promise;
    }

    async function __wbg_init_once(module_or_path) {

        if (module_or_path !== undefined) {
            if (Object.getPrototypeOf(module_or_path) === Object.prototype) {
                ({module_or_path} = module_or_path)
            } else {
                console.warn('using deprecated parameters for the initialization function; pass a single object instead')
            }
        }

        if (module_or_path === undefined && script_src !== undefined) {
            module_or_path = script_src.replace(/\.js$/, "_bg.wasm");
        }
        const imports = __wbg_get_imports();

        if (typeof module_or_path === 'string' || (typeof Request === 'function' && module_or_path instanceof Request) || (typeof URL === 'function' && module_or_path instanceof URL)) {
            module_or_path = fetch(module_or_path);
        }

        const { instance, module } = await __wbg_load(await module_or_path, imports);

        return __wbg_finalize_init(instance, module);
    }

    return Object.assign(__wbg_init, { initSync }, exports);
})({ __proto__: null });

// Observe decoded byte counts regardless of the HTTP content encoding. Keep the
// original response (and URL) for streaming compilation and browser code caching.
async function fetchStartupWasm(url, report, priority = "auto") {
    const response = await fetch(url, { priority });
    if (response.ok && response.body) {
        let received = 0;
        let reported = 0;
        void response.clone().body.pipeTo(new WritableStream({
            write(chunk) {
                received += chunk.byteLength;
                if (received - reported >= 128 * 1024) {
                    reported = received;
                    report(received);
                }
            },
            close() {
                if (received !== reported) report(received);
            },
        })).catch(() => {
            // The original stream delivers any download failure to Wasm initialization.
        });
    }
    return response;
}

// Keep one pending original per decoder and preserve the engine's requested order.
function stackDecodeQueue(files, decoders) {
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

// The build includes the classic wasm-bindgen bindings and both worker helpers.
const { BrowserImage, BrowserRetouch, BrowserStacker, app_version, decode_stack_camera, preview_file, source_order } = wasm_bindgen;

// Leave room for the shared stack working set, preview conversion and exports.
const maxRetainedBytes = 512 * 1024 * 1024;
const maxSingleResultBytes = 768 * 1024 * 1024;
const retained = new Map();
const resultBackings = new Map();
const retainedFiles = new Map();
const captureIds = new Map();
const retouch = new Map();
const exportsInProgress = new Map();
const projectNames = new Map();
const journals = new Map();
const pendingCheckpoints = new Map();
let writingCheckpoint = false;
let retouchTail = Promise.resolve();
let retainedBytes = 0;
let active = null;
let previewing = null;
let sourceInspector = null;
// Retain only the current thumbnail band and latest preview per target until answered.
const inspecting = new Map();
let viewport = [1, 1];
const previews = new Map();
let wiggle = null;
let fileDecoders = null;
const thumbnails = new Map();
const nearby = new Map();

// Source inspection can decode on a separate worker while this one owns a stack.
const workerMode = new URL(self.location.href).searchParams;
const sourceOnly = workerMode.has("sources");
const decodeOnly = workerMode.has("decode");
let inspectLocally = sourceOnly;
const engineUrl = new URL("./engine_bg.wasm", self.location.href);
const bindings = wasm_bindgen({
    // Let the workspace preload lead while both modules are downloading.
    module_or_path: (sourceOnly || decodeOnly) ? engineUrl : fetchStartupWasm(engineUrl,
        received => postMessage({ type: "startup-download", received }), "low"),
});
const wasm = bindings.then(() => {
    if (!sourceOnly && !decodeOnly) postMessage({ type: "version", version: app_version() });
});
if (sourceOnly) void wasm.catch(() => postMessage({ type: "inspector-unavailable" }));
let engine = (sourceOnly || decodeOnly) ? null : openDevice();

function openDevice() {
    const opening = wasm.then(() => {
        if (!navigator.gpu) {
            throw new Error("This browser doesn’t provide WebGPU for stacking. Open the workspace to preview photos and save a project for desktop.");
        }
        return BrowserStacker.open();
    });
    opening.then(
        (stacker) => postMessage({ type: "ready", maxBufferBytes: stacker.max_buffer_bytes }),
        (error) => postMessage({ type: "unavailable", message: diagnostic(error) }),
    );
    return opening;
}

self.addEventListener("message", ({ data }) => {
    if (decodeOnly) {
        void prepareCameraFile(data);
        return;
    }
    switch (data.type) {
        case "order-sources":
            void wasm.then(() => {
                const indices = source_order(data.paths);
                postMessage({ type: "source-order", id: data.id, indices }, [indices.buffer]);
            }).catch(error => {
                postMessage({ type: "source-order", id: data.id, message: diagnostic(error) });
            });
            break;
        case "preview-viewport":
            viewport = data.viewport;
            break;
        case "preview":
            nearby.delete(data.id);
            if (inspecting.get("neighbor")?.id === data.id) {
                // Promotion keeps the same token. The helper already owns its reply.
                previews.delete(data.target);
                break;
            }
            if (active && !inspectLocally) {
                inspectSource(data);
                break;
            }
            if (previewing?.request.type === "preview" && previewing.request.id === data.id) {
                previews.delete(data.target);
            } else {
                previews.set(data.target, data);
            }
            decodeNextPreview();
            break;
        case "warm-previews":
            nearby.clear();
            for (const request of data.requests) {
                if (inspecting.get("neighbor")?.id === request.id) continue;
                if (previewing?.request.type !== "preview" || previewing.request.id !== request.id) {
                    nearby.set(request.id, request);
                }
            }
            decodeNextPreview();
            break;
        case "drop-preview":
            previews.delete(data.target);
            inspecting.delete(data.target);
            sourceInspector?.postMessage(data);
            decodeNextPreview();
            break;
        case "thumbnail":
            if (!inspectLocally && (active || !paired(data.sourceId))) {
                inspectSource(data);
                break;
            }
            thumbnails.set(data.id, data);
            decodeNextPreview();
            break;
        case "drop-thumbnails":
            for (const id of data.ids) {
                thumbnails.delete(id);
                inspecting.delete(id);
            }
            sourceInspector?.postMessage(data);
            break;
        case "retry-device":
            if (!sourceOnly && !active) engine = openDevice();
            break;
        case "stack":
            void stack(data);
            break;
        case "live-preview-received":
            if (active?.id === data.id) {
                active.previewInFlight = false;
                sendLatestPreview(active);
            }
            break;
        case "pause":
        case "resume":
        case "cancel":
            if (active?.id === data.id) control(data.type, active);
            break;
        case "export":
        case "export-preview":
        case "result-preview":
        case "retouch-result-thumbnail":
            enqueueResult(() => deliver(data));
            break;
        case "inspect-pixel":
            enqueueResult(async () => {
                const { result, point } = data;
                const sample = JSON.parse((await cachedResult(result))?.source_at(...point) ?? "null");
                postMessage({ type: "inspected-pixel", result, point, sample });
            });
            break;
        case "restore-result":
            resultBackings.set(data.result, { key: data.backing, size: data.size, names: data.names });
            retainedFiles.set(data.result, data.files);
            captureIds.set(data.result, data.sourceIds);
            break;
        case "drop-results":
            enqueueResult(() => {
                for (const id of data.ids) forgetResult(id);
                for (const id of data.documents || []) forgetEditor(id);
            });
            break;
        case "result-effect":
            enqueueResult(() => renderEffect(data));
            break;
        case "clear-result-effect":
            releaseEffect();
            break;
        case "cancel-retouch-export": {
            const exporting = exportsInProgress.get(data.id);
            if (exporting) exporting.cancelled = true;
            break;
        }
        case "retouch-start":
        case "retouch-input":
        case "retouch-samples":
        case "retouch-view":
        case "retouch-export-preview":
        case "retouch-project":
        case "retouch-recover":
        case "retouch-export":
        case "retouch-saved":
        case "retouch-alternate":
            if (data.type === "retouch-export") exportsInProgress.set(data.id, data);
            retouchTail = retouchTail.then(async () => {
                if (data.input?.action !== "capture" || data.input.text === "initial") return edit(data);
                try {
                    await edit(data);
                } finally {
                    postMessage({ type: "retouch-capture-finished", document: data.document,
                        index: data.input.numbers[0] });
                }
            }).catch(error => {
                if (data.type === "retouch-export") {
                    postMessage({ type: "operation-error", id: data.id, message: diagnostic(error) });
                } else if (data.type === "retouch-export-preview") {
                    postMessage({ type: "export-preview-error", id: data.id, message: diagnostic(error) });
                } else if (error?.name === "MissingProjectOriginals") {
                    postMessage({ type: "retouch-needs-originals", document: data.document, message: diagnostic(error) });
                } else {
                    postMessage({ type: "retouch-error", document: data.document, message: diagnostic(error) });
                }
            }).finally(() => {
                if (data.type === "retouch-export") exportsInProgress.delete(data.id);
                if (data.previewId) postMessage({ type: "retouch-settled", previewId: data.previewId });
            });
            break;
        case "clear":
            retouchTail = retouchTail.then(() => {
                for (const editor of retouch.values()) editor.free();
                retouch.clear();
                projectNames.clear();
                for (const { snapshot } of pendingCheckpoints.values()) snapshot.free();
                pendingCheckpoints.clear();
                journals.clear();
                retainedFiles.clear();
                captureIds.clear();
                resultBackings.clear();
                for (const { image } of retained.values()) image.free();
                retained.clear();
                retainedBytes = 0;
            });
            thumbnails.clear();
            previews.clear();
            inspecting.clear();
            sourceInspector?.terminate();
            sourceInspector = null;
            nearby.clear();
            releaseEffect();
            break;
    }
});

function diagnostic(error) {
    return error instanceof Error ? error.message : String(error);
}

function sendBytes(message, bytes) {
    postMessage({ ...message, bytes }, [bytes.buffer]);
}

function sendRaster(message, raster) {
    try {
        const [previewWidth, previewHeight] = raster.raster_dimensions();
        sendBytes({ ...message, previewWidth, previewHeight }, raster.take_bytes());
    } finally {
        raster.free();
    }
}

// A sandbox can reject nested workers synchronously or fail their script load
// later. Reuse this worker's Wasm and defer decoding until any stack has finished.
function useLocalInspector() {
    sourceInspector?.terminate();
    sourceInspector = null;
    inspectLocally = true;
    for (const request of inspecting.values()) {
        if (request.type === "thumbnail") thumbnails.set(request.id, request);
        else if (!previews.has(request.target)) previews.set(request.target, request);
    }
    inspecting.clear();
    decodeNextPreview();
}

function inspectSource(request) {
    inspecting.set(request.type === "thumbnail" ? request.id : request.target, request);
    try {
        if (!sourceInspector) {
            const inspector = new Worker(new URL("./worker.js?sources", self.location.href));
            sourceInspector = inspector;
            inspector.addEventListener("error", event => {
                event.preventDefault();
                if (sourceInspector === inspector) useLocalInspector();
            });
            inspector.addEventListener("message", ({ data }) => {
                if (sourceInspector !== inspector) return;
                if (data.type === "inspector-unavailable") return useLocalInspector();
                if (data.type === "thumbnail" || data.type === "thumbnail-error") {
                    inspecting.delete(data.id);
                } else {
                    for (const [key, pending] of inspecting) {
                        if (pending.type === "preview" && pending.id === data.id) inspecting.delete(key);
                    }
                }
                if (data.bytes) publishPhoto(data);
                else postMessage(data);
                decodeNextPreview();
            });
        }
        sourceInspector.postMessage(request);
    } catch {
        useLocalInspector();
    }
}

function sendLatestPreview(request) {
    if (request.previewInFlight || !request.latestPreview) return;
    const { bytes, ...info } = request.latestPreview;
    request.latestPreview = null;
    request.previewInFlight = true;
    sendBytes({ ...info, type: "live-preview", id: request.id }, bytes);
}

// The workspace file token identifies one original across the independent
// viewport and thumbnail requests. Names and timestamps need not be unique.
function fitsSource(request) {
    return request?.type === "preview" && request.sourceId !== undefined
        && request.target !== "inspect" && !request.region;
}

function paired(sourceId) {
    if (sourceId === undefined) return false;
    const matches = request => fitsSource(request) && request.sourceId === sourceId;
    return matches(previewing?.request) || matches(inspecting.get("neighbor"))
        || [...previews.values()].some(matches) || [...nearby.values()].some(matches);
}

function publishPhoto({ tile, sourceId, ...photo }) {
    if (tile && sourceOnly) {
        postMessage({ ...photo, sourceId, tile }, [photo.bytes.buffer, tile.bytes.buffer]);
        return;
    }
    sendBytes(photo, photo.bytes);
    if (tile) {
        for (const [id, request] of thumbnails) {
            if (request.sourceId === sourceId) {
                thumbnails.delete(id);
                sendBytes({ type: "thumbnail", id, geometry: photo.geometry, ...tile }, tile.bytes);
                break;
            }
        }
    }
}

function decodeNextPreview() {
    if (active) return;
    // Share the existing thumbnail worker. Keep at most one fitted neighbor
    // there so a direction change can discard the rest of the pending band.
    if (!inspectLocally && !inspecting.has("neighbor")) {
        // Keep the closest neighbor on the direct delivery path.
        const [, next] = nearby.values();
        if (next) {
            nearby.delete(next.id);
            inspectSource({ ...next, target: "neighbor" });
        }
    }
    // A reversal or failed preview can orphan a paired tile. Restore it to
    // normal service as soon as its matching preview leaves the queue.
    for (const [id, tile] of thumbnails) {
        if (inspectLocally) break;
        if (!paired(tile.sourceId)) {
            thumbnails.delete(id);
            inspectSource(tile);
        }
    }
    if (previewing) return;
    const request = previews.get("source") || previews.get("inspect") || previews.get("hover")
        || previews.get("detail") || previews.get("neighbor")
        || (inspectLocally && [...thumbnails.values()].find(tile => !paired(tile.sourceId)))
        || nearby.values().next().value;
    if (!request) return;
    if (request.type === "preview") {
        nearby.delete(request.id);
        for (const [target, queued] of previews) {
            if (queued.id === request.id) previews.delete(target);
        }
    } else {
        thumbnails.delete(request.id);
    }

    const { id, file, type } = request;
    const done = wasm.then(async () => {
        const withTile = fitsSource(request);
        const preview = await preview_file(file, withTile ? undefined : type === "thumbnail", ...(request.viewport ?? [1, 1]),
            true, request.target === "inspect", request.region ? new Uint32Array(request.region) : undefined);
        const [width, height] = preview.dimensions();
        const geometry = { width, height, baseWidth: width, baseHeight: height, x: 0, y: 0 };
        const companion = withTile && preview.take_thumbnail();
        if (!companion) {
            sendRaster({ type, id, geometry }, preview);
            return;
        }
        try {
            const [previewWidth, previewHeight] = preview.raster_dimensions();
            const [w, h] = companion.raster_dimensions();
            const tile = { previewWidth: w, previewHeight: h, bytes: companion.take_bytes() };
            publishPhoto({ type, id, geometry, previewWidth, previewHeight, bytes: preview.take_bytes(),
                sourceId: request.sourceId, tile });
        } finally {
            companion.free();
            preview.free();
        }
    }).catch((error) => {
        postMessage({ type: `${type}-error`, id, message: diagnostic(error) });
    }).finally(() => {
        previewing = null;
        decodeNextPreview();
    });
    previewing = { request, done };
}

async function control(action, request) {
    try {
        if (!request.task) {
            if (action === "cancel") request.cancelled = true;
            return;
        }
        if (action === "pause") await request.task.pause();
        else if (action === "resume") request.task.resume();
        else if (action === "cancel") request.task.cancel();
    } catch (error) {
        postMessage({ type: "control-error", id: request.id, message: diagnostic(error) });
    }
}

async function prepareCameraFile(file) {
    try {
        await wasm;
        const frame = await decode_stack_camera(file);
        if (frame) postMessage(frame, frame.filter(ArrayBuffer.isView).map(array => array.buffer));
        else postMessage(null);
    } catch {
        postMessage(null);
    }
}

function openFileDecoders() {
    const count = Math.min(3, Math.max(0, (navigator.hardwareConcurrency ?? 1) - 2));
    const readers = [];
    for (let index = 0; index < count; ++index) {
        try {
            const worker = new Worker(new URL("./worker.js?decode", self.location.href));
            let received = null;
            let available = true;
            function finish(frame) {
                const notify = received;
                received = null;
                notify?.(frame ?? undefined);
            }
            worker.addEventListener("message", ({ data }) => finish(data));
            worker.addEventListener("error", () => {
                available = false;
                finish(undefined);
            });
            readers.push(async (file) => {
                if (!available || received || !/\.jpe?g$/i.test(file.name)) return undefined;
                return new Promise(resolve => {
                    received = resolve;
                    try {
                        worker.postMessage(file);
                    } catch {
                        finish(undefined);
                    }
                });
            });
        } catch {
            break;
        }
    }
    return readers;
}

async function stack({ id, files, settings, sourceIds, background = false, replay }) {
    const request = { id, task: null, cancelled: false, previewInFlight: false, latestPreview: null };
    let prefetch;
    active = request;
    try {
        await previewing?.done;
        await retouchTail;
        const stacker = await engine;
        const serializedSettings = JSON.stringify(settings);
        for (const [index, file] of files.entries()) {
            const message = await stacker.capacity_error(file, serializedSettings, files.length, index === 0);
            if (request.cancelled) {
                postMessage({ type: "cancelled", id });
                return;
            }
            if (message) {
                postMessage({ type: "stack-error", id, needsDesktop: true, message });
                return;
            }
        }
        evictResults(0, [], true);
        if (!settings.check_frames && files.length >= 8 && files.some(file => /\.jpe?g$/i.test(file.name))) {
            fileDecoders ??= openFileDecoders();
            prefetch = stackDecodeQueue(files, fileDecoders);
        }
        request.task = stacker.start(files, serializedSettings, (serialized) => {
            const snapshot = JSON.parse(serialized);
            request.cancelled = snapshot.state === "Idle" && snapshot.cancel_acknowledged;
            postMessage({ type: "job-state", id, snapshot });
        }, background ? undefined : (info, bytes) => {
            request.latestPreview = { ...JSON.parse(info), bytes };
            sendLatestPreview(request);
        }, background, replay ? JSON.stringify(replay) : undefined, prefetch?.load);
        const image = await request.task.done;
        // Commit ownership only after the stack fits and its preview is ready.
        try {
            const review = JSON.parse(image.frame_review());
            const provenance = JSON.parse(image.provenance());
            const geometry = JSON.parse(image.geometry());
            const size = geometry.width * geometry.height * 12 + geometry.depthBytes + geometry.inspectionBytes;
            const names = files.map(file => file.name);
            const key = await writeResult(image);
            if (background) {
                if (!key) throw new Error("Could not save the full-resolution result. Free browser storage and retry.");
                postMessage({
                    type: "result", id, geometry, review, provenance, backing: key,
                    embeddedProfile: image.has_embedded_profile(),
                });
                image.free();
                return;
            }
            await retouchTail;
            evictResults(size);
            if (!key && retainedBytes + size > Math.max(maxSingleResultBytes, size)) {
                throw new Error("Browser storage is full. Close a project whose results you have saved, then retry this stack.");
            }
            sendRaster({
                type: "result", id, geometry, viewport, total: files.length, review, provenance,
                embeddedProfile: image.has_embedded_profile(), backing: key,
            }, image.preview_raster(...viewport));
            if (key) resultBackings.set(id, { key, size, names });
            retained.set(id, { image, size });
            retainedFiles.set(id, files);
            captureIds.set(id, sourceIds);
            retainedBytes += size;
        } catch (error) {
            image.free();
            throw error;
        }
    } catch (error) {
        const message = diagnostic(error);
        if (request.cancelled) {
            postMessage({ type: "cancelled", id });
        } else {
            postMessage({ type: "stack-error", id, message, frame: error?.frame });
        }
    } finally {
        prefetch?.close();
        request.task?.free();
        active = null;
        decodeNextPreview();
    }
}

function enqueueResult(action) {
    retouchTail = retouchTail.then(action).catch(error => {
        postMessage({ type: "error", message: diagnostic(error) });
    });
}

function forgetResident(id) {
    const entry = retained.get(id);
    if (entry) {
        entry.image.free();
        retained.delete(id);
        retainedBytes -= entry.size;
    }
}

function forgetEditor(id) {
    retouch.get(id)?.free();
    retouch.delete(id);
    projectNames.delete(id);
    releaseCheckpoint(id);
    journals.delete(id);
}

function forgetResult(id) {
    forgetResident(id);
    forgetEditor(id);
    resultBackings.delete(id);
    retainedFiles.delete(id);
    captureIds.delete(id);
}

function evictResults(incoming, keep = [], flush = false) {
    for (const id of retained.keys()) {
        if (!flush && retainedBytes + incoming <= Math.max(maxRetainedBytes, incoming)) break;
        if (!keep.includes(id) && resultBackings.has(id)) forgetResident(id);
    }
}

async function resultFile(key, create) {
    if (!/^[A-Za-z0-9_-]{1,120}$/.test(key)) throw new Error("Invalid result backing.");
    const root = await navigator.storage.getDirectory();
    const directory = await root.getDirectoryHandle("pancake-stack-results", { create });
    return directory.getFileHandle(key, { create });
}

async function writeResult(image) {
    const key = crypto.randomUUID();
    let handle;
    try {
        const file = await resultFile(key, true);
        handle = await file.createSyncAccessHandle();
        let offset = 0;
        image.write_cache(bytes => {
            const count = handle.write(bytes, { at: offset });
            if (count !== bytes.length) throw new Error("Browser storage could not write the entire result.");
            offset += count;
        });
        handle.truncate(offset);
        handle.flush();
        return key;
    } catch {
        return null;
    } finally {
        handle?.close();
    }
}

async function cachedResult(id, keep = []) {
    await wasm;
    const entry = retained.get(id);
    if (entry) {
        retained.delete(id);
        retained.set(id, entry);
        return entry.image;
    }
    const backing = resultBackings.get(id);
    if (!backing) return null;
    evictResults(backing.size, keep);
    let file;
    try {
        file = await resultFile(backing.key, false);
    } catch {
        throw new Error("This result is missing from local storage. Open the project and choose Rebuild result.");
    }
    const image = await readResultCache(file, backing.names);
    retained.set(id, { image, size: backing.size });
    retainedBytes += backing.size;
    return image;
}

async function readResultCache(file, names) {
    const handle = await file.createSyncAccessHandle();
    let offset = 0;
    try {
        return BrowserImage.read_cache(limit => {
            const bytes = new Uint8Array(limit);
            const read = handle.read(bytes, { at: offset });
            offset += read;
            return bytes.subarray(0, read);
        }, names);
    } finally {
        handle.close();
    }
}

function releaseEffect() {
    if (wiggle) {
        wiggle.worker.terminate();
        wiggle = null;
    }
}

function wiggleWorker() {
    if (wiggle) return wiggle;
    const worker = new Worker(new URL("./wiggle-worker.js", self.location.href), { type: "module" });
    const renderer = { worker, result: null, pending: null };
    wiggle = renderer;
    worker.addEventListener("message", ({ data }) => {
        if (wiggle !== renderer || renderer.pending !== data.id) return;
        renderer.pending = null;
        if (data.type === "result-effect") postMessage(data, [data.bytes.buffer]);
        else {
            renderer.result = null;
            postMessage(data);
        }
    });
    worker.addEventListener("error", (event) => {
        if (wiggle !== renderer) return;
        worker.terminate();
        wiggle = null;
        if (renderer.pending !== null) {
            postMessage({ type: "result-effect-error", id: renderer.pending, message: event.message || "The Wiggle worker is unavailable." });
        }
    });
    return renderer;
}

function requestWiggle(image, request) {
    const renderer = wiggleWorker();
    if (renderer.pending !== null) throw new Error("A Wiggle frame is still being rendered.");
    const next = { ...request, type: "render" };
    const transfer = [];
    if (renderer.result !== request.result) {
        const source = image.wiggle_source();
        try {
            next.geometry = source.geometry();
            next.colors = source.take_colors();
            next.samples = source.take_samples();
            transfer.push(next.colors.buffer, next.samples.buffer);
        } finally {
            source.free();
        }
    }
    renderer.worker.postMessage(next, transfer);
    renderer.pending = request.id;
    renderer.result = request.result;
}

async function renderEffect(request) {
    const { id, result, mode, viewport: size = viewport } = request;
    try {
        const image = await cachedResult(result);
        if (!image) throw new Error("Select a retained result first.");
        if (mode === "depth") {
            const preview = image.depth_preview(...size);
            try {
                const [width, height] = preview.dimensions();
                sendBytes({ type: "result-effect", id, width, height }, preview.take_bytes());
            } finally {
                preview.free();
            }
            return;
        }
        requestWiggle(image, request);
    } catch (error) {
        postMessage({ type: "result-effect-error", id, message: diagnostic(error) });
    }
}

async function deliver({ type, id, result, artifact, name, viewport: size = viewport }) {
    try {
        const image = await cachedResult(result);
        if (!image) throw new Error("Select a retained result first.");
        if (type === "result-preview") {
            sendRaster({ type, id, result, viewport: size, geometry: JSON.parse(image.geometry()) }, image.preview_raster(...size));
        } else if (type === "retouch-result-thumbnail") {
            sendRaster({ type, result }, image.preview_raster(176, 128));
        } else if (type === "export-preview") {
            const preview = image.export_preview(JSON.stringify(artifact));
            const [width, height] = preview.raster_dimensions();
            sendRaster({ type, id, width, height }, preview);
        } else {
            let lastPercent = -1;
            const progress = (completed, total) => {
                if (artifact.kind === "source-attribution") {
                    const percent = Math.floor(100 * completed / total);
                    if (percent === lastPercent) return;
                    lastPercent = percent;
                }
                postMessage({ type: "export-progress", id, completed, total });
            };
            sendBytes({ type: "export", id }, image.export(JSON.stringify(artifact), name, progress));
        }
    } catch (error) {
        postMessage({
            type: type === "export" ? "operation-error" : `${type}-error`,
            id, message: diagnostic(error),
        });
    }
}


async function edit(command) {
    await wasm;
    const { type, document, file, result, viewport: size = viewport } = command;
    let editor = retouch.get(document);
    if (type === "retouch-start" && !editor) {
        const stack = await cachedResult(result);
        if (!stack) throw new Error("Select a completed stack.");
        editor = stack.retouch();
        if (command.project) editor.set_stack_project(JSON.stringify(command.project));
        editor.set_capture_labels(JSON.stringify(retainedFiles.get(result).map(file => file.name)));
        retouch.set(document, editor);
    }
    if (type === "retouch-project" && command.operation === "open") {
        if (editor?.dirty()) throw new Error("Save the open Retouch project before opening another workspace.");
        const opened = await openRetouchFile(file, command.originals || []);
        releaseCheckpoint(document);
        editor?.free();
        retouch.set(document, opened);
        projectNames.set(document, file.name);
        editor = opened;
    }
    if (type === "retouch-recover") {
        if (editor?.dirty()) throw new Error("Save the open project before recovering another workspace.");
        const recovered = await recoverEdits(command.local?.lastModified);
        const opened = recovered ?? (command.local
            ? await openRetouchFile(command.local, []) : null);
        if (!opened) throw new Error("No retouch recovery is available.");
        releaseCheckpoint(document);
        editor?.free();
        retouch.set(document, opened);
        if (!recovered && command.local) projectNames.set(document, command.local.name);
        else projectNames.delete(document);
        editor = opened;
    }
    if (!editor) throw new Error("Finish a stack or open a Retouch project.");
    if (type === "retouch-start" && command.area) {
        editor.select_quality_region(Uint32Array.from(command.area));
    }
    const before = editor.save_point();
    const previousComparison = editor.comparison_state();
    let image = true;
    switch (type) {
        case "retouch-input": {
            if (command.input.action === "capture") {
                const frame = command.input.numbers[0];
                const source = await cachedResult(result);
                const original = retainedFiles.get(result)?.[frame];
                if (source && original) {
                    editor.pin_original(await editor.admit_frame(source, await engine, frame, original, scratchBacking), frame);
                    break;
                }
            }
            if (command.input.action === "suggest") {
                const [x, y] = command.input.numbers;
                const source = await cachedResult(result);
                const files = retainedFiles.get(result);
                const candidates = [];
                if (source && files) {
                    for (const frame of source.brush_frames(x, y, files.length)) {
                        try {
                            await editor.admit_frame(source, await engine, frame, files[frame], scratchBacking);
                            candidates.push(frame);
                        } catch {
                            // Another registered capture can still cover this point.
                        }
                    }
                }
                image = editor.auto_source(x, y, Uint32Array.from(candidates));
                break;
            }
            image = editor.input(JSON.stringify(command.input));
            if (!image && ["down", "move"].includes(command.input.action)) return;
            break;
        }
        case "retouch-alternate": {
            if (result === command.alternate) throw new Error("Choose a different stack result.");
            const current = await cachedResult(result);
            const alternate = await cachedResult(command.alternate, [result]);
            if (!alternate) throw new Error("The alternate render is unavailable.");
            if (current) editor.pin_alternate(current, alternate);
            else editor.pin_workfile_alternate(alternate);
            break;
        }
        case "retouch-samples":
            image = false;
            for (const input of command.samples) {
                image = editor.input(JSON.stringify(input)) || image;
            }
            break;
        case "retouch-project":
            if (command.operation === "import-mask") await editor.import_mask(file);
            if (command.operation === "relink") {
                await editor.relink(await engine, command.frame, file, scratchBacking);
            }
            if (command.operation === "relink-all") {
                const stack = await cachedResult(result);
                const originals = retainedFiles.get(result);
                if (stack && originals) await linkCaptures(editor, stack, originals);
                let linked = 0;
                for (const candidate of command.files) {
                    try {
                        if (await editor.relink_matching(await engine, candidate, scratchBacking)) linked++;
                    } catch {
                        // Each matching original is independent. Report any links still missing.
                    }
                }
                editor.report_relinked(linked);
            }
            break;
        case "retouch-export": {
            const { id, artifact, name, savePoint, localProject } = command;
            const actual = Array.from(editor.save_point());
            if (!Array.isArray(savePoint) || actual.length !== savePoint.length ||
                actual.some((point, index) => point !== savePoint[index])) {
                throw new Error("This Retouch revision changed. Reopen Export and try again.");
            }
            let prepared = actual;
            if (artifact.kind === "project") {
                try {
                    const stack = await cachedResult(result);
                    const files = retainedFiles.get(result);
                    if (stack && files) await linkCaptures(editor, stack, files, command);
                } finally {
                    prepared = Array.from(editor.save_point());
                    if (prepared.some((point, index) => point !== actual[index])) {
                        postMessage({ type: "retouch-prepared", id, document, before: actual, after: prepared });
                        postMessage(retouchState(editor, command));
                    }
                }
            }
            if (command.cancelled) return;
            const bytes = localProject
                ? editor.local_copy()
                : await editor.export(JSON.stringify(artifact), name, async (completed, total) => {
                    postMessage({ type: "export-progress", id, completed, total });
                    await yieldToInput();
                    return !command.cancelled;
                });
            if (command.cancelled) return;
            sendBytes({ type: "retouch-file", document, id, revision: editor.revision(), savePoint: prepared }, bytes);
            return;
        }
        case "retouch-export-preview": {
            const { id, revision, artifact } = command;
            const preview = editor.delivery_preview(JSON.stringify(artifact), revision);
            const [width, height] = preview.raster_dimensions();
            sendRaster({ type: "export-preview", id, width, height }, preview);
            return;
        }
        case "retouch-saved":
            editor.saved(command.savePoint);
            return;
    }
    const event = retouchState(editor, command);
    event.previewId = command.previewId;
    if (image) {
        const detail = Uint32Array.from(command.detail || []);
        const selecting = ["capture", "suggest"].includes(command.input?.action);
        if (selecting) postMessage(event);
        else sendRaster(event, editor.preview(...size, detail, "after"));
        const sourceChanged = selecting || event.opening || type === "retouch-start" ||
            previousComparison !== editor.comparison_state();
        if (event.opening || type === "retouch-start" || type === "retouch-view") {
            sendRaster({ type: "retouch-comparison", document, previewId: command.previewId, bounds: event.bounds, detailed: event.detailed, original: true },
                editor.preview(...size, detail, "before"));
        }
        const sourceVisible = Boolean(event.state.pinned_donor) || previousComparison !== editor.comparison_state();
        if (event.detailed && sourceChanged && sourceVisible) {
            sendRaster({ type: "retouch-comparison", document, previewId: command.previewId, bounds: event.outputBounds, detailed: false },
                editor.preview(...size, new Uint32Array(), "source"));
        }
        if (sourceVisible && (sourceChanged || type === "retouch-view")) {
            sendRaster({ type: "retouch-comparison", document, previewId: command.previewId, bounds: event.bounds, detailed: event.detailed },
                editor.preview(...size, detail, "source"));
        }
    } else {
        postMessage(event);
    }
    if (editor.dirty() && editor.save_point().some((value, index) => before[index] !== value)) {
        queueCheckpoint(document, editor.checkpoint());
    }
}

function retouchState(editor, { type, document, operation, detail }) {
    const opening = type === "retouch-recover" || (type === "retouch-project" && operation === "open");
    const state = JSON.parse(editor.state());
    return {
        type: "retouch-state", document, state, dirty: editor.dirty(),
        opening,
        bounds: detail || [...editor.bounds()], detailed: Boolean(detail), revision: editor.revision(),
        savePoint: Array.from(editor.save_point()), hasSelection: state.selection,
        outputBounds: Array.from(editor.bounds()),
        projectName: projectNames.get(document),
        stackProject: opening ? editor.stack_project() : undefined,
    };
}

async function linkCaptures(editor, stack, files, command) {
    const links = [];
    for (const [index, file] of files.entries()) {
        if (command?.cancelled) throw new Error("Export cancelled.");
        let digest = editor.known_fingerprint(index);
        if (!digest.length) {
            try {
                digest = new Uint8Array(await crypto.subtle.digest("SHA-256", await file.arrayBuffer()));
            } catch {
                // Already admitted repairs remain saveable when an untouched source is unavailable.
            }
        }
        links.push([file.name, digest.length ? [...digest] : null]);
    }
    editor.catalog(stack, JSON.stringify(links));
}

// Amortize synchronous FileReader overhead during sequential validation and paging.
// A single read-ahead window per file also bounds retained memory for large projects.
function fileRanges(file) {
    const reader = new FileReaderSync();
    let start = 0, bytes = new Uint8Array();
    return (at, count) => {
        if (at < start || at + count > start + bytes.length) {
            start = at;
            bytes = new Uint8Array(reader.readAsArrayBuffer(file.slice(at, at + Math.max(count, 512 * 1024))));
        }
        return bytes.subarray(at - start, at - start + count);
    };
}

async function openRetouchFile(file, originals) {
    if (file.size > 1024 * 1024 * 1024) throw new Error("The workfile exceeds this browser's supported size.");
    const range = fileRanges(file);
    let offset = 0;
    const read = limit => {
        const bytes = range(offset, limit);
        offset += bytes.length;
        return bytes;
    };
    const header = range(0, 8);
    if ([3, 5].includes(header[6])) {
        const hint = BrowserRetouch.linked_cache_hint(read);
        offset = 0;
        let cached;
        if (hint) {
            const [key, names] = JSON.parse(hint);
            try { cached = await readResultCache(await resultFile(key, false), names); }
            catch { /* A missing or stale cache is rebuilt from the linked originals. */ }
        }
        return BrowserRetouch.open_linked(await engine, read, originals, cached);
    }
    return BrowserRetouch.open_backed(read, (start, size) => ({
        read(at, count) {
            if (at < 0 || at + count > size) throw new Error("Retouch storage page is outside the original donor.");
            return range(start + at, count);
        },
        dispose() {},
    }));
}


async function scratchBacking() {
    if (!navigator.storage?.getDirectory) return null;
    const root = await navigator.storage.getDirectory();
    const directory = await root.getDirectoryHandle("pancake-retouch-scratch", { create: true });
    const name = crypto.randomUUID();
    const file = await directory.getFileHandle(name, { create: true });
    if (!file.createSyncAccessHandle) {
        await directory.removeEntry(name);
        return null;
    }
    const handle = await file.createSyncAccessHandle();
    let end = 0;
    return {
        append(bytes) {
            if (handle.write(bytes, { at: end }) !== bytes.length) throw new Error("Donor scratch storage is full.");
            end += bytes.length;
        },
        read(offset, count) {
            const bytes = new Uint8Array(count);
            if (handle.read(bytes, { at: offset }) !== count) throw new Error("Donor scratch storage is incomplete.");
            return bytes;
        },
        dispose() {
            handle.close();
            void directory.removeEntry(name).catch(() => {});
        },
    };
}


let recoveryDatabase;
function recoveryDb() {
    recoveryDatabase ??= new Promise((resolve, reject) => {
        const request = indexedDB.open("pancake-retouch-recovery", 1);
        request.onupgradeneeded = () => request.result.createObjectStore("checkpoints");
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
    });
    return recoveryDatabase;
}

function releaseCheckpoint(document) {
    pendingCheckpoints.get(document)?.snapshot.free();
    pendingCheckpoints.delete(document);
    journals.delete(document);
}

function queueCheckpoint(document, snapshot) {
    pendingCheckpoints.get(document)?.snapshot.free();
    pendingCheckpoints.set(document, { snapshot, updated: Date.now() });
    if (!writingCheckpoint) void writeCheckpoints();
}

async function writeCheckpoints() {
    writingCheckpoint = true;
    while (pendingCheckpoints.size) {
        const [document, { snapshot, updated }] = pendingCheckpoints.entries().next().value;
        pendingCheckpoints.delete(document);
        try {
            if (!navigator.storage?.getDirectory) throw new Error("Local recovery storage is unavailable.");
            postMessage({ type: "retouch-recovery-status", document, message: "Saving recovery copy…" });
            await writeCheckpoint(document, snapshot, updated);
            if (!pendingCheckpoints.has(document)) postMessage({ type: "retouch-recovery-status", document, message: "" });
        } catch (error) {
            postMessage({ type: "retouch-recovery-status", document, message: "Recovery could not be saved. " + diagnostic(error) });
        } finally {
            snapshot.free();
        }
    }
    writingCheckpoint = false;
}

function yieldToInput() {
    if (globalThis.scheduler?.yield) return scheduler.yield();
    return new Promise(resolve => {
        const { port1, port2 } = new MessageChannel();
        port1.onmessage = () => { port1.close(); port2.close(); resolve(); };
        port2.postMessage(null);
    });
}

// A recovered editor can still be reading pages long after a newer journal was
// published, including in a different tab. Hold shared leases for the worker's
// lifetime. Only journals created with this protocol are eligible for cleanup.
const journalLeases = new Map();
function retainJournal(name) {
    if (!navigator.locks || !name.startsWith("leased-")) return;
    if (!journalLeases.has(name)) {
        const ready = new Promise((resolve, reject) => {
            navigator.locks.request("pancake-recovery-" + name, { mode: "shared" }, () => {
                resolve();
                return new Promise(() => {});
            }).catch(reject);
        });
        journalLeases.set(name, ready);
    }
    return journalLeases.get(name);
}

async function pruneJournals(parent, current) {
    if (!navigator.locks) return;
    for await (const [name, directory] of parent.entries()) {
        if (directory.kind !== "directory" || name === current || !/^leased-[0-9a-f-]{36}$/.test(name)) continue;
        await navigator.locks.request("pancake-recovery-" + name, { ifAvailable: true }, async lock => {
            // A different worker may have published and closed since our transaction.
            if (lock && (await latestCheckpoint())?.name !== name) {
                await parent.removeEntry(name, { recursive: true });
            }
        });
    }
}

async function writeCheckpoint(document, snapshot, updated) {
    let journal = journals.get(document);
    if (!journal) {
        journal = { name: (navigator.locks ? "leased-" : "") + crypto.randomUUID(), assets: 0 };
        journals.set(document, journal);
    }
    const root = await navigator.storage.getDirectory();
    const parent = await root.getDirectoryHandle("pancake-retouch-recovery", { create: true });
    await retainJournal(journal.name);
    const directory = await parent.getDirectoryHandle(journal.name, { create: true });
    for (let index = journal.assets; index < snapshot.asset_count(); index++) {
        const file = await directory.getFileHandle("asset-" + index, { create: true });
        const handle = await file.createSyncAccessHandle();
        try {
            let offset = 0;
            handle.truncate(0);
            const stream = snapshot.stream(index);
            try {
                let start = performance.now();
                for (;;) {
                    const bytes = stream.next_chunk();
                    if (!bytes.length) break;
                    if (handle.write(bytes, { at: offset }) !== bytes.length) throw new Error("Recovery storage is full.");
                    offset += bytes.length;
                    if (performance.now() - start >= 8) {
                        await yieldToInput();
                        if (journals.get(document) !== journal) return;
                        start = performance.now();
                    }
                }
            } finally {
                stream.free();
            }
            handle.flush();
        } finally {
            handle.close();
        }
        journal.assets = index + 1;
    }
    const store = await recoveryDb();
    if (journals.get(document) !== journal) return;
    await new Promise((resolve, reject) => {
        const transaction = store.transaction("checkpoints", "readwrite");
        transaction.oncomplete = resolve;
        transaction.onabort = () => reject(transaction.error);
        transaction.objectStore("checkpoints").put({
            name: journal.name, count: snapshot.asset_count(), header: snapshot.header(), updated,
        }, "latest");
    });
    if (!journal.published) {
        journal.published = true;
        void pruneJournals(parent, journal.name).catch(() => {});
    }
}

async function latestCheckpoint() {
    const store = await recoveryDb();
    return new Promise((resolve, reject) => {
        const request = store.transaction("checkpoints").objectStore("checkpoints").get("latest");
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
    });
}

async function recoverEdits(after = 0) {
    const entry = await latestCheckpoint();
    if (!entry || (after && (entry.updated || 0) <= after)) return null;
    await retainJournal(entry.name);
    const root = await navigator.storage.getDirectory();
    const parent = await root.getDirectoryHandle("pancake-retouch-recovery");
    const directory = await parent.getDirectoryHandle(entry.name);
    // Immutable File snapshots outlive this call and allow random reads after restoration.
    const readers = [];
    for (let index = 0; index < entry.count; index++) {
        const file = await (await directory.getFileHandle("asset-" + index)).getFile();
        readers.push(fileRanges(file));
    }
    return BrowserRetouch.recover(entry.header, readers);
}
