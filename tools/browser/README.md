# simnet in the browser

[docs/try](../../docs/try) is a static page that runs the bittensor SDK and simnet in a web worker, on [Pyodide](https://pyodide.org) 314.0.8. The SDK and simnet are the wheels from PyPI. The SDK's Rust core has no browser build, so this folder makes one.

| File | What it does |
|---|---|
| `build-core.sh WORK OUT` | downloads the source of bittensor-core 0.1.24 from PyPI, applies the patch and builds the wheel. Needs Rust 1.93.0 with the `wasm32-unknown-emscripten` target, and Emscripten 5.0.3. |
| `core-browser.patch` | the changes: it leaves out what needs an operating system (keyfiles, Ledger, mining, proofs, network calls) |
| `rustc-wrapper`, `cargo-locate` | let the SCALE macros read workspaces that the source archive contains only in part |
| `wheel.py` | packs the build into a wheel; a name that was left out refuses when it is called |
| `bytecode.mjs` | compiles the page's Python modules ahead, so that it starts sooner |
| `licences.py` | writes `docs/try/licences.txt` |

To check it, with Node 24:

```sh
npm ci
node page.mjs            # what the page's buttons run
node suite.mjs replay    # simnet's own tests, in the browser's Python: the 107 mainnet epochs
node suite.mjs rest      # and the others
```

All three take the path of another core wheel as their last argument. CI runs them on every change, and builds the core from its source when this folder changes.

`docs/try/browser.py` holds the two stand-ins the page needs: the SDK's second thread, and `ckzg`.
