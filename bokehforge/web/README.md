# Stackroom web assets

Stackroom serves checked-in browser bundles. To change the URL state,
Spark viewer or server renderer, use Node.js 24 and run these commands from this directory.

```sh
npm ci
npm run build
npm test
```

Commit the source and generated bundle together. `npm run check` verifies
strict TypeScript and checks that the served asset matches the source.

The viewer loads Spark separately from the shared Three.js camera and the
server video client. Keep the Spark package and the converter revision in
`src/bokehforge/review/splat_spark.py` in sync. The warm path uses Spark 2.4's pager,
worker data layout and sort state. The depth worker in `spark-depth.js`
assumes one static, untransformed extended RAD mesh. It mirrors texture
layer writes and replaces Spark 2.4's internal `readbackDepth` for this
mesh. When updating Spark, verify the layer layout, mapping versions,
depth bias and sort lifecycle against the pinned source. Check `spark.js`
and bump the IndexedDB schema in `spark-cache.js` if cached data
or rendering changes. To test conversion, cold and warm WebGL draws and
storage fallback, run from `bokehforge/` with Playwright Chromium installed.

```sh
STACKROOM_SPARK_BUILD_LOD=/path/to/build-lod uv run --frozen pytest tests/test_splat_spark.py
```
