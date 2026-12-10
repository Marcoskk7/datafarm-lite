# Explicit resource manifests and deployment bindings

`tools/reproduction_resources.py` is standard-library deployment infrastructure.
It reuses `ArtifactRef` and the `ArtifactStore` layout (`sha256/xx/hash.json` or
`.blob`); it does not add an IR, task registry or mutable artifact identity.
It never constructs a writable ArtifactStore for verification.

## Inputs

`--roots roots.json`: a nonempty object of logical root names to explicitly
selected absolute directories, e.g. `{"run":"/data/history","robot":"/data/robot-package"}`.
Roots are deployment-specific and must remain outside Git when private.
There is no automatic external-root, credential or network discovery.

`--selection selection.json` uses `datafarm.reproduction-selection/1`:

```json
{
  "schema": "datafarm.reproduction-selection/1",
  "resources": [
    {"id":"scene","type":"scene-workspace","root":"run","relative_path":"smoke/scene","tree":true},
    {"id":"episode","type":"episode-reference","root":"run","relative_path":"smoke/episode-ref.json","dependencies":["scene"]},
    {"id":"source","type":"source-snapshot","root":"run","relative_path":"source57","tree":true,"version":"FULL_HISTORICAL_SHA","license":"MIT"}
  ],
  "artifact_stores": [{"root":"run","relative_path":"smoke/scene/store"}],
  "locator_mappings": [{"original":"/historical/source57","root":"run","relative_path":"source57"}]
}
```

`tree:true` enumerates all regular files under that explicitly selected directory;
links, junctions, credential names and `.git` are refused rather than skipped.
A file selection leaves `tree` absent/false. Directory IDs are expanded into file
IDs (`<group-id>/<SHA256 of relative member name>`; portable even for Unicode names), and dependency references to a directory ID expand to every selected member.
Metadata: `id`, `type`, `root`, `relative_path`, `source`, `version`, `license`,
`acquisition_method`, `required_by`, `dependencies`, `availability`, `sha256`,
`file_size`, `reason`, `access`, `redistribution_allowed`, optional `artifact_ref`.
SHA/size are measured; supplied pins must match. Metadata defaults to UNKNOWN,
private, and not approved for redistribution, never an inferred license.

Unavailable rows use `MISSING`, `BLOCKED` or `UNKNOWN` with a recovery `reason`
and optionally the expected historical SHA/size. Verification is BLOCKED and
pack/restore/bindings refuse an incomplete closure. Do not replace missing
historical source with current main. A manifest itself is not acquisition proof.

## Closure and identity

All selected `.json` files are parsed strictly (duplicate keys/nonfinite values
rejected). Actual `{kind,sha256,media_type?}` ArtifactRefs resolve recursively
first against the explicitly supplied stores, then against explicitly selected
standalone files with the exact raw-byte SHA and compatible media type (`.json`
for JSON, `.blob` for an opaque carrier; other binaries declare `artifact_ref`). Missing/corrupt refs fail closed;
each resolved reference becomes an explicit dependency. Arbitrary provenance
hashes, locators, JSON embedded in logs, USD references, URDF meshes and external
paths are **not automatically inferred dependencies**. Select those resources
explicitly using their existing inventories/source pins. This limitation prevents
credential/old-directory discovery and must not be mistaken for complete source
asset analysis. Binary files are hashed, not deserialized.

The deterministic `manifest_sha256` hashes canonical JSON excluding that field.
It is a manifest identity, not a replacement for individual content hashes or
source-bound SceneGraph/Episode/Judge identities. No artifact is reserialized;
backup/restore retain the exact original bytes.

## Commands

```bash
python tools/reproduction_resources.py manifest --selection selection.json --roots roots.json --output resources.json
python tools/reproduction_resources.py verify --manifest resources.json --roots roots.json --output verify.json
python tools/reproduction_resources.py bindings --manifest resources.json --roots restored-roots.json --output bindings.json
```

Bindings contain resource ID/hash → physical path, ArtifactStore directories,
and directory/file `locator_mappings` of `{original,physical_path}`. Mapping
names must target selected files or selected descendants. The deployment runner
may explicitly consume these mappings (e.g. trusted-host read-only namespace
binds or derived non-frozen deployment indexes). The resource tool does **not**
monkeypatch Judge, rewrite frozen paths, execute a runner, certify bwrap isolation
or assume native loaders understand a new mapping automatically.

Frozen Judge and its transitive dependencies are marked `protected`. Private
manifests/bindings must be outside any Git checkout. Signed URLs, credential
metadata and common key filenames are rejected. This is a defensive filter,
**not a complete DLP scan**: the authorized host must select sanitized resources
and preserve the existing role/UID isolation. Filesystem modes do not isolate
malicious programs running under the same UID.

Schemas: `schemas/reproduction-selection.schema.json`,
`schemas/reproduction-resources.schema.json`, `schemas/reproduction-bindings.schema.json`.
The standard-library validator adds cross-file/hash/edge/security checks beyond
JSON Schema. Software tests do not prove production or historical readiness.
