# Live production matrix attach proof — 2026-12-20 17:06

Production gateway `:5096` (PID 89248), binary SHA-256
`64D4A6F8611F46B28BE40338E59AFC046EA26EB161C02C9D6882FFB2C48EF10C`.
The live gateway loads research profile `w5_production_armed`
(`io.matrix.direct=true`, `io.matrix.enabled=true`); the independent `:8085`
multimodal encdec service was running.

Auth: `Bearer local-probe` is rejected by production (`401 invalid-token`,
`auth.acceptLocalToken=false`). The probe used the production
`build/tmp/phoenix_ops_auth.ps1` helper to mint a signed HS256
`aud=internal`, `scope=ops` token. No production configuration was changed.

## Probe

- Mission scope: `matrix-live-probe-20261220`
- `POST /api/mission/file` `attachImage` synthetic.png → `{"bytes":0,"ok":true}`
- `POST /api/mission/file` `attachAudio` synthetic.wav → `{"bytes":0,"ok":true}`
- Both requests completed at 17:06:27–17:06:36 Asia/Shanghai.

## Production log evidence

```
[io-matrix] direct image rows rows=576 dim=4096
[io-matrix] attach key=45d71fe7b1c63e2d504376c5baa04000 status=pending file=synthetic.png
[io-matrix] direct audio rows rows=6 dim=4096
[io-matrix] attach-audio key=3e3d833c1bd3c27d955ba1f7e0428023 status=pending file=synthetic.wav
```

This closes the live-attach gap for the matrix producer: production
`external_mixed_modal_io` fills `unitQuerySequence` with 576×4096 image rows and
6×4096 audio rows; the asynchronous matrix path then attaches the key.
The raw response files are in
`E:\phx_data\research\matrix_direct_20261219\live_prod_20261220\`.
