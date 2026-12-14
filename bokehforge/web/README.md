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
`src/bokehforge/review/splat_spark.py` in sync. To test conversion and WebGL
drawing with Chromium, run from `bokehforge/` with Playwright Chromium installed.

```sh
STACKROOM_SPARK_BUILD_LOD=/path/to/build-lod uv run --frozen pytest tests/test_splat_spark.py
```
