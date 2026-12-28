# workflow-app-models

The list of local models the Workflow app offers for download. The app ships with a copy of this list and fetches
the current one from here, so models can be added or replaced without an app update.

The app reads:

```
https://raw.githubusercontent.com/DerSchmidtpunkt/workflow-app-models/main/v1/local-models.json
```

Only the list lives here. The models themselves are downloaded from Hugging Face, every file from a pinned commit
and checked against its SHA-256 before it is used.

## Format

`v1/` holds format version 1. A change that older app versions can't read goes into a new folder (`v2/`) with a
higher `formatVersion`; `v1/` stays for the app versions that read it.

| Field | Meaning |
|---|---|
| `formatVersion` | `1` in this folder. |
| `updated` | Day of the last change, `YYYY-MM-DD`. The app keeps the newer of this list and the one it ships with. |
| `models[].id` | Stable id that workflows save. Never reused for another model. |
| `models[].name`, `summary` | Shown in the app's settings. |
| `models[].summaries` | Optional: `summary` in other languages by two-letter code, such as `{"de": "…"}`. English stays in `summary`. App versions that don't know the field show `summary`. |
| `models[].repo`, `revision` | Hugging Face repository and the full commit hash every file is downloaded from. |
| `models[].platforms` | `macOS` and/or `iOS` (iOS includes iPadOS). |
| `models[].minimumMemoryGB` | Installed memory a device needs, in GB as sold. |
| `models[].capabilities` | `tools`, `structuredOutput`, `vision` (the model reads images), `reasoning` (the model can think before it answers, and thinking can be switched on and off). App versions that don't know a capability ignore it. |
| `models[].defaults` | Optional: how the model writes best, used unless the person or an agent sets something else. Any of `temperature` (0 to 2), `topP` (0.05 to 1) or `topK` (1 to 200, not together with `topP`), `reasoning` (`true`/`false`) and `toolHints` (text added to the instructions of agents with tools; replaces the app's own). App versions without these settings ignore it. |
| `models[].extraEOSTokens` | End-of-turn tokens the model's config doesn't declare. |
| `models[].license`, `licenseURL` | The model's license. |
| `models[].files[]` | `path`, `size` in bytes and lowercase hex `sha256` of every file the app downloads. |

## Rules for changes

1. Every change goes through a pull request; the check has to pass.
2. Set `updated` to the day of the change. Without a newer date, apps that came with a newer list keep theirs.
3. Never reuse an `id`. A new version of a model at another revision may keep its id; the app then downloads it
   again.
4. Remove a model only when it has to go: apps can't offer it for download any more.
5. Test a new model in the app on the smallest device it is listed for before adding it.
6. Keep the copy in the app (`workflow-app/LocalModels/local-models.json`) the same as this list when a release is
   built.

## Checking locally

```sh
python3 scripts/validate.py            # format only
python3 scripts/validate.py --online   # also checks every file on Hugging Face
```

## License

The list is released under CC0 1.0 (see `LICENSE`). Each model has its own license, given in the list.
